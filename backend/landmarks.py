"""Merge optional Colab observations without replacing or inferring local measurements."""
import math

from .media_vision import _overlap


def _check_vector(values, dimensions):
    if len(values) != dimensions or not all(0 <= v <= 1 for v in values):
        raise ValueError("Malformed MediaPipe coordinates")


def attach(media, frames, fps):
    """Create short-lived overlay track IDs by matching adjacent boxes, never identities."""
    if not isinstance(frames, list) or not 1 <= len(frames) <= 1200:
        raise ValueError("Unexpected MediaPipe frames")
    latest = []
    events = []
    next_id = 1
    last_motion = {}
    for index, frame in enumerate(frames):
        time = frame["time"]
        if abs(index / fps - time) > .15 or time < 0 or not math.isfinite(time):
            raise ValueError("Unexpected MediaPipe timestamp")
        if len(frame["faces"]) > 4 or len(frame["poses"]) > 4:
            raise ValueError("Too many detections per frame")
        for pose in frame["poses"]:
            if len(pose["points"]) != 33:
                raise ValueError("Unknown pose layout")
            for point in pose["points"]:
                _check_vector(point, 3)
        for face in frame["faces"]:
            _check_vector(face["box"], 4)
            if not 0 < len(face["points"]) <= 64 or min(face["box"][2:]) <= 0:
                raise ValueError("Invalid face result")
            for point in face["points"]:
                _check_vector(point, 2)
            for field in ("roll_deg", "pitch_deg", "yaw_deg", "eye_ratio", "mouth_ratio"):
                if face.get(field) is not None and not math.isfinite(face[field]):
                    raise ValueError("Invalid face measurements")
            best = max(latest, key=lambda f: _overlap(f["box"], face["box"]), default=None)
            if fps >= 2 and best and _overlap(face["box"], best["box"]) > .3:
                latest.remove(best)
                key = face["id"] = best["id"]
                angles = [(k, abs(face[k] - best[k])) for k in ("roll_deg", "pitch_deg", "yaw_deg")
                          if None not in (face.get(k), best.get(k))]
                if angles and time - last_motion.get(key, -5) > 1:
                    axis, delta = max(angles, key=lambda v: v[1])
                    if 8 < delta < 90:
                        name = {"roll_deg": "侧倾", "pitch_deg": "俯仰", "yaw_deg": "偏转"}[axis]
                        events.append(dict(time=time, type="head_motion",
                                           text=f"MediaPipe · 轨迹 {key} · {name}变化约 {delta:.1f}°",
                                           text_en=f"MediaPipe · track {key} · {axis[:-4]} change ≈ {delta:.1f}°"))
                        last_motion[key] = time
            else:
                face["id"] = next_id
                next_id += 1
        latest = list(frame["faces"])
    media.update(landmarks=frames, landmark_fps=fps)
    media["events"] = sorted(media["events"] + events, key=lambda item: item["time"])
