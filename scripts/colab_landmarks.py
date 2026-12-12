"""Optional MediaPipe pass for a silent, downsampled clip on a Colab GPU runtime."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path


_VL_MODELS = {
    "face_landmarker.task": (
        "face_landmarker/face_landmarker/float16/1",
        "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
    ),
    "pose_landmarker_lite.task": (
        "pose_landmarker/pose_landmarker_lite/float16/1",
        "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a",
    ),
}

# Run native code in a fresh interpreter. A failed EGL initialization must
# neither kill the Colab notebook kernel nor interfere with an earlier ASR pass.
# This also works if the caller runs the entire file with exec() in a notebook.
_VL_VISION_WORKER = r'''
import json
import math
import os
import subprocess
import sys
from pathlib import Path

if not os.environ.get("COLAB_RELEASE_TAG") or Path.cwd() != Path("/content"):
    raise RuntimeError("Colab GPU runtime required")
subprocess.run(["nvidia-smi", "-L"], stdout=subprocess.DEVNULL, check=True, timeout=15)

import cv2
import mediapipe as mp
import numpy as np

directory = Path(sys.argv[1])
delegate = getattr(mp.tasks.BaseOptions.Delegate, sys.argv[2])
vision = mp.tasks.vision
POINTS = (33, 160, 158, 133, 153, 144, 362, 385, 387, 263, 373, 380,
          61, 13, 291, 14, 1, 168, 70, 105, 107, 336, 334, 300, 10, 152)


def face_record(landmarks, transform, width, height):
    if len(landmarks) < 468 or transform is None:
        return None
    coords = np.asarray([(v.x, v.y) for v in landmarks], dtype=np.float64)
    matrix = np.asarray(transform, dtype=np.float64)
    if matrix.shape != (4, 4) or not np.isfinite(coords).all() or not np.isfinite(matrix).all():
        return None
    if np.linalg.norm(matrix[3, :3]) > np.linalg.norm(matrix[:3, 3]):
        matrix = matrix.T
    # Remove global scale before using the Z-Y-X Euler decomposition.
    left, scale, right = np.linalg.svd(matrix[:3, :3])
    if min(scale) < 1e-7 or np.linalg.det(left @ right) <= 0:
        return None
    rotation = left @ right
    cosine = math.hypot(rotation[0, 0], rotation[1, 0])
    if cosine < 1e-6:
        return None
    yaw = math.degrees(math.atan2(-rotation[2, 0], cosine))
    pitch = math.degrees(math.atan2(rotation[2, 1], rotation[2, 2]))
    pixels = coords * (width, height)
    baseline = pixels[263] - pixels[33]
    roll = math.degrees(math.atan2(baseline[1], baseline[0]))

    def distance(i, j):
        return math.dist(pixels[i], pixels[j])

    eye_r, eye_l, mouth = distance(33, 133), distance(362, 263), distance(61, 291)
    if min(eye_r, eye_l, mouth) < 1:
        return None
    ratio_r = (distance(160, 144) + distance(158, 153)) / (2 * eye_r)
    ratio_l = (distance(385, 380) + distance(387, 373)) / (2 * eye_l)
    eyes, lips = (ratio_l + ratio_r) / 2, distance(13, 14) / mouth
    if not all(math.isfinite(v) for v in (eyes, lips, roll, yaw, pitch)):
        return None
    clipped = np.clip(coords, 0, 1)
    low, high = clipped.min(axis=0), clipped.max(axis=0)
    if min(high - low) < 1e-5:
        return None
    return {
        "box": np.round(np.r_[low, high - low], 6).tolist(),
        "points": np.round(clipped[list(POINTS)], 6).tolist(),
        "roll_deg": round(roll, 3), "yaw_deg": round(yaw, 3), "pitch_deg": round(pitch, 3),
        "eye_ratio": round(eyes, 5), "mouth_ratio": round(lips, 5),
    }


def pose_record(landmarks):
    if len(landmarks) != 33:
        return None
    xyz = np.asarray([(point.x, point.y, point.visibility) for point in landmarks], dtype=np.float64)
    if not np.isfinite(xyz).all():
        return None
    outside = ((xyz[:, :2] < 0) | (xyz[:, :2] > 1)).any(axis=1)
    xyz[outside, 2] = 0  # never show an extrapolated joint at the edge
    return {"points": np.round(np.clip(xyz, 0, 1), 6).tolist()}


def options(name):
    return mp.tasks.BaseOptions(model_asset_path=str(directory / name), delegate=delegate)


face_options = vision.FaceLandmarkerOptions(
    base_options=options("face_landmarker.task"), running_mode=vision.RunningMode.VIDEO,
    num_faces=4, output_facial_transformation_matrixes=True, output_face_blendshapes=False,
)
pose_options = vision.PoseLandmarkerOptions(
    base_options=options("pose_landmarker_lite.task"), running_mode=vision.RunningMode.VIDEO,
    num_poses=4, output_segmentation_masks=False,
)
capture = cv2.VideoCapture("/content/vision.mp4")
if not capture.isOpened():
    raise RuntimeError("Cannot decode vision.mp4")
fps = capture.get(cv2.CAP_PROP_FPS)
if not 0 < fps <= 10.001:
    raise ValueError("Expected a constant frame rate up to 10 fps")
expected = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
rows = []
try:
    with vision.FaceLandmarker.create_from_options(face_options) as faces, \
         vision.PoseLandmarker.create_from_options(pose_options) as bodies:
        while True:
            ok, bgr = capture.read()
            if not ok:
                break
            height, width = bgr.shape[:2]
            if len(rows) >= 1200 or max(width, height) > 640:
                raise ValueError("Downsampled clip exceeds processing limits")
            timestamp = len(rows) / fps
            millis = round(timestamp * 1000)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            fr = faces.detect_for_video(image, millis)
            pr = bodies.detect_for_video(image, millis)
            if not rows:
                (directory / "initialized").touch()
            row = {"time": round(timestamp, 6), "faces": [], "poses": []}
            if not rows:
                row["delegate"] = delegate.name
            matrices = fr.facial_transformation_matrixes
            for points, matrix in zip(fr.face_landmarks[:4], matrices):
                try:
                    face = face_record(points, matrix, width, height)
                except (ArithmeticError, ValueError, np.linalg.LinAlgError):
                    continue
                if face:
                    row["faces"].append(face)
            for points in pr.pose_landmarks[:4]:
                pose = pose_record(points)
                if pose:
                    row["poses"].append(pose)
            rows.append(row)
finally:
    capture.release()
if not rows or (expected > 0 and len(rows) != expected):
    raise RuntimeError("Incomplete video decode")
with (directory / "result.json").open("w", encoding="utf-8") as out:
    json.dump(rows, out, separators=(",", ":"), allow_nan=False)
print("MediaPipe", mp.__version__, "delegate=" + delegate.name, "frames", len(rows),
      "faces", sum(len(r["faces"]) for r in rows), "poses", sum(len(r["poses"]) for r in rows))
'''


def run_verity_landmarks():
    content = Path("/content")
    if not os.environ.get("COLAB_RELEASE_TAG") or not content.is_dir():
        raise RuntimeError("Use a Google Colab GPU instance via XichuColab")
    devices = subprocess.check_output(["nvidia-smi", "-L"], text=True, timeout=15)
    if "GPU " not in devices:
        raise RuntimeError("No NVIDIA GPU found in the Colab instance")
    destination = content / "landmarks.json"
    destination.unlink(missing_ok=True)
    metadata = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,nb_frames",
        "-of", "json", str(content / "vision.mp4")
    ], timeout=20))
    streams = metadata["streams"]
    if len(streams) != 1 or streams[0].get("codec_type") != "video":
        raise ValueError("Expected exactly one silent video stream")
    video = streams[0]
    if max(video["width"], video["height"]) > 640 or int(video.get("nb_frames", 0)) > 1200:
        raise ValueError("Expected at most 640 pixels on the long side and 1200 frames")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                    "mediapipe==1.3.0"], check=True, timeout=300)
    with tempfile.TemporaryDirectory(prefix="vl-landmarks-", dir=content) as work:
        directory = Path(work)
        for filename, (location, digest) in _VL_MODELS.items():
            url = f"https://storage.googleapis.com/mediapipe-models/{location}/{filename}"
            for attempt in range(2):
                try:
                    with urllib.request.urlopen(url, timeout=30) as response:
                        payload = response.read(10_000_000)
                    if hashlib.sha256(payload).hexdigest() != digest:
                        raise ValueError("MediaPipe model hash mismatch")
                    (directory / filename).write_bytes(payload)
                    break
                except OSError:
                    if attempt:
                        raise
        for delegate in ("GPU", "CPU"):
            result = subprocess.run([sys.executable, "-c", _VL_VISION_WORKER, work, delegate],
                                    cwd=content, capture_output=True, text=True, timeout=900)
            if result.returncode == 0:
                (directory / "result.json").replace(destination)
                print(result.stdout.strip())
                return
            if delegate == "GPU" and not (directory / "initialized").exists():
                print("MediaPipe GPU initialization unavailable. Trying the native delegate inside this Colab GPU runtime.")
                continue
            raise RuntimeError("Colab MediaPipe worker failed: " + result.stderr[-1000:])


if globals().get("__name__", "__main__") == "__main__":
    run_verity_landmarks()
