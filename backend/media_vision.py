"""Objective, local image measurements from uniformly timed preview samples."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np


def _overlap(a, b):
    x, y, w, h = a
    xx, yy, ww, hh = b
    intersection = max(0, min(x + w, xx + ww) - max(x, xx)) * max(0, min(y + h, yy + hh) - max(y, yy))
    return intersection / (w * h + ww * hh - intersection)


def _feature_points(gray, box):
    x, y, w, h = box
    points = cv2.goodFeaturesToTrack(gray[y:y+h, x:x+w], maxCorners=18, qualityLevel=0.04,
                                     minDistance=max(3, w // 12), blockSize=5)
    if points is None:
        return np.empty((0, 2), np.float32)
    return points.reshape(-1, 2) + np.array([x, y], np.float32)


def _track_flow(old, gray, points):
    """Reject features with inconsistent forward/backward Lucas-Kanade flow."""
    opts = dict(winSize=(15, 15), maxLevel=2)
    moved, status, _ = cv2.calcOpticalFlowPyrLK(old, gray, points, None, **opts)
    reverse, back, _ = cv2.calcOpticalFlowPyrLK(gray, old, moved, None, **opts)
    ok = status[:, 0].astype(bool) & back[:, 0].astype(bool)
    ok &= np.linalg.norm(points - reverse, axis=1) <= 1.5
    ok &= (moved >= 0).all(axis=1) & (moved < gray.shape[::-1]).all(axis=1)
    if ok.sum() < 4:
        return None
    delta = np.median((moved - points)[ok], axis=0)
    return moved[ok], delta


def _find_eyes(detector, gray, box):
    x, y, w, h = box
    if w < 52:
        return None
    top = y + h // 8
    eyes = detector.detectMultiScale(gray[top:y + 3 * h // 5, x:x+w], scaleFactor=1.1,
                                      minNeighbors=4, minSize=(w // 8, h // 8), maxSize=(w // 2, h // 2))
    candidates = [(x + int(i + a / 2), top + int(j + b / 2), int(a + b)) for i, j, a, b in eyes]
    pairs = [(a, b) for a in candidates for b in candidates
             if 0.23 * w <= b[0] - a[0] <= 0.6 * w and abs(a[1] - b[1]) <= 0.16 * h
             and a[0] < x + w / 2 < b[0]]
    if not pairs:
        return None
    left, right = max(pairs, key=lambda pair: pair[0][2] + pair[1][2])
    return np.array([left[:2], right[:2]], dtype=np.float32)


def _eye_texture(gray, eyes, box):
    """Horizontal gradients within each eye, later compared to a rolling baseline."""
    _, _, w, h = box
    rx, ry = max(5, round(w * 0.09)), max(3, round(h * 0.052))
    texture = []
    for x, y in np.rint(eyes).astype(int):
        region = gray[max(0, y - ry):y + ry, max(0, x - rx):x + rx]
        if region.shape != (2 * ry, 2 * rx):
            return None
        gradient = cv2.Sobel(region, cv2.CV_32F, 1, 0)
        texture.append(float(np.mean(np.abs(gradient))))
    return np.array(texture)


def _region_motion(diff, box, body=False):
    x, y, w, h = box
    if body:
        roi = diff[y + h:y + 3 * h, max(0, x - w):x + 2 * w]
        if roi.shape[0] < h * 0.45:
            return None
    else:
        roi = diff[y + h * 3 // 5:y + h * 9 // 10, x + w // 5:x + w * 4 // 5]
    return round(float(np.mean(roi > 24)), 4) if roi.size else None


@dataclass
class Track:
    id: int
    box: tuple
    last_detection: float
    points: np.ndarray
    eyes: np.ndarray | None = None
    seen_eyes: float = -10
    baseline: np.ndarray | None = None
    dip: float | None = None
    roll: float | None = None
    roll_time: float = -10
    stats: dict = field(default_factory=dict)

    def advance(self, previous, gray):
        if len(self.points) < 4:
            return False
        updated = _track_flow(previous, gray, self.points)
        if updated is None:
            return False
        self.points, delta = updated
        x, y, w, h = self.box
        if np.linalg.norm(delta) > w / 2:
            return False
        self.box = (max(0, min(gray.shape[1] - w, round(x + float(delta[0])))),
                    max(0, min(gray.shape[0] - h, round(y + float(delta[1])))), w, h)
        if self.eyes is not None:
            self.eyes += delta
        return True

    def observe(self, gray, eye_detector, diff, t, rate, emit):
        x, y, w, h = self.box
        if t == self.last_detection:
            pair = _find_eyes(eye_detector, gray, self.box)
            if pair is not None:
                self.eyes, self.seen_eyes = pair, t
                dx, dy = pair[1] - pair[0]
                angle = round(math.degrees(math.atan2(dy, dx)), 1)
                if self.roll is not None and t - self.roll_time <= 1.5 and abs(self.roll - angle) >= 8:
                    emit(t, "head_motion", f"轨迹 {self.id} · 双眼连线倾角变化 {abs(self.roll - angle):.1f}°",
                         f"Track {self.id} · eye-line tilt changed by {abs(self.roll - angle):.1f}°", self.id)
                self.roll, self.roll_time = angle, t
        if t - self.seen_eyes > 0.65:
            self.eyes = self.roll = self.baseline = self.dip = None
        self.stats["end"] = t
        self.stats["observations"] += 1
        if self.eyes is not None and rate >= 8:
            texture = _eye_texture(gray, self.eyes, self.box)
            if texture is not None:
                self._blink(texture, t, rate, emit)
        body = face = None
        if diff is not None:
            body = _region_motion(diff, self.box, True)
            face = _region_motion(diff, self.box)
            if body is not None and body > 0.14:
                emit(t, "body_motion", f"轨迹 {self.id} · 下方区域变化 {body:.0%}",
                     f"Track {self.id} · {body:.0%} change below face", self.id)
            if face is not None and face > 0.15:
                emit(t, "face_motion", f"轨迹 {self.id} · 下半脸区域变化 {face:.0%}",
                     f"Track {self.id} · {face:.0%} lower face region change", self.id)
        height, width = gray.shape
        points = self.points[:10]
        if self.eyes is not None:
            points = np.vstack([self.eyes, points])
        return {
            "id": self.id,
            "box": [round(x / width, 5), round(y / height, 5), round(w / width, 5), round(h / height, 5)],
            "points": np.round(np.clip(points / (width, height), 0, 1), 5).tolist(),
            "roll_deg": self.roll, "body_motion": body, "face_motion": face,
        }

    def _blink(self, texture, t, rate, emit):
        if self.baseline is None:
            if np.min(texture) > 8:
                self.baseline = texture
            return
        self.stats["eye_seconds"] += 1 / rate
        ratio = texture / np.maximum(self.baseline, 1)
        if np.max(ratio) < 0.62 and self.dip is None:
            self.dip = t
        elif self.dip is not None:
            if t - self.dip > 0.42:
                self.dip = self.baseline = None
            elif np.min(ratio) > 0.84:
                if t - self.dip >= 0.07:
                    self.stats["blink_candidates"] += 1
                    emit(self.dip, "blink", f"轨迹 {self.id} · 双眼纹理短暂变化，疑似眨眼",
                         f"Track {self.id} · brief eye texture dip, possible blink", self.id, t)
                self.dip = None
        else:
            self.baseline = 0.9 * self.baseline + 0.1 * texture


class Tracker:
    def __init__(self, rate):
        self.rate = rate
        self.face = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_alt2.xml")
        self.eyes = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_eye_tree_eyeglasses.xml")
        if self.face.empty() or self.eyes.empty():
            raise RuntimeError("OpenCV cascade files are missing.")
        self.active = []
        self.tracks = []
        self.detected = -10
        self.last_scan = None

    def sample(self, gray, previous, diff, t, cut, emit, motion=0):
        if cut:
            self.active = []
            self.last_scan = None
        if self.active and previous is not None and diff is not None and cv2.countNonZero(diff):
            self.active = [a for a in self.active if a.advance(previous, gray)]
        if self.last_scan is None or t - self.detected >= 0.32:
            self.detected = t
            # Avoid repeating a full scan over a static slide with no detections.
            if (self.active or self.last_scan is None
                    or cv2.mean(cv2.absdiff(gray, self.last_scan))[0] > 0.25):
                self.last_scan = gray
                self.detect(gray, t)
        usable = diff if not cut and motion < 0.15 else None
        return [a.observe(gray, self.eyes, usable, t, self.rate, emit) for a in self.active]

    def detect(self, gray, t):
        boxes = self.face.detectMultiScale(cv2.equalizeHist(gray), scaleFactor=1.14,
                                           minNeighbors=6, minSize=(40, 40))
        boxes = sorted([tuple(map(int, b)) for b in boxes], key=lambda b: -b[2])[:8]
        pairs = sorted(((_overlap(track.box, box), i, j) for i, track in enumerate(self.active)
                        for j, box in enumerate(boxes)), reverse=True)
        matched, used = set(), set()
        for similarity, i, j in pairs:
            if similarity < 0.28 or i in matched or j in used:
                continue
            matched.add(i)
            used.add(j)
            track = self.active[i]
            track.box, track.last_detection = boxes[j], t
            track.points = _feature_points(gray, track.box)
        self.active = [a for a in self.active if t - a.last_detection <= 0.67]
        for j, box in enumerate(boxes):
            if j in used:
                continue
            idx = len(self.tracks) + 1
            stats = dict(id=idx, start=t, end=t, observations=0, eye_seconds=0, blink_candidates=0)
            self.tracks.append(stats)
            self.active.append(Track(idx, box, t, _feature_points(gray, box), stats=stats))


def analyze_video(stream, out: Path, width: int, height: int, rate: float, duration: float, progress):
    cv2.setNumThreads(2)
    tracker = Tracker(rate)
    events, frames, segments, sharpness, brightness = [], [], [], [], []
    last_event = {}
    previous = previous_histogram = None
    gap = max(30.0, duration / 240)

    def emit(t, category, text, text_en, track_id=None, end=None):
        key = category, track_id
        if category not in ("scene", "blink") and t - last_event.get(key, -duration - 10) < max(2.0, duration / 400):
            return
        last_event[key] = t
        event = dict(time=t, type=category, text=text, text_en=text_en)
        if track_id is not None:
            event["track_id"] = track_id
        if end is not None:
            event["end"] = end
        events.append(event)

    count = width * height * 3
    while raw := stream.read(count):
        if len(raw) != count:
            raise ValueError("Truncated preview frame.")
        t = round(len(frames) / rate, 3)
        if t >= duration:
            continue
        frame = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        _, deviation = cv2.meanStdDev(cv2.Laplacian(gray, cv2.CV_16S))
        sharpness.append(float(deviation[0, 0] ** 2))
        brightness.append(cv2.mean(gray)[0])
        histogram = cv2.calcHist([frame], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3)
        diff = cv2.absdiff(gray, previous) if previous is not None else None
        motion = cv2.countNonZero(cv2.compare(diff, 24, cv2.CMP_GT)) / gray.size if diff is not None else 0.0
        cut = False
        if previous is not None:
            distance = cv2.compareHist(histogram, previous_histogram, cv2.HISTCMP_BHATTACHARYYA)
            cut = distance >= 0.75 or (motion > 0.45 and distance > 0.43)
            if cut:
                emit(t, "scene", "画面明显切换", "Scene change")
            elif motion >= 0.2:
                emit(t, "motion", f"画面变化 {motion:.0%}", f"Frame change {motion:.0%}")
        since = t - segments[-1]["start"] if segments else 0
        if not segments or (cut and since >= max(0.75, duration / 480)) or since >= gap:
            name = f"key-{len(segments) + 1:05d}.jpg"
            ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 86])
            if not ok:
                raise ValueError("Unable to encode keyframe.")
            (out / name).write_bytes(jpeg.tobytes())
            if segments:
                segments[-1]["end"] = t
            segments.append(dict(start=t, end=duration, thumbnail=name))
        faces = tracker.sample(gray, previous, diff, t, cut, emit, motion)
        frames.append({"time": t, "faces": faces, "motion": round(motion, 4)})
        previous, previous_histogram = gray, histogram
        progress(min(99, 55 + int(t / duration * 45)), "vision")
    if not frames:
        raise ValueError("FFmpeg decoded no frames.")
    eye_seconds = sum(row["eye_seconds"] for row in tracker.tracks)
    blinks = sum(row["blink_candidates"] for row in tracker.tracks)
    for row in tracker.tracks:
        row["eye_seconds"] = round(row["eye_seconds"], 3)
        if not row["eye_seconds"]:
            row["blink_candidates"] = None
    quality = dict(sharpness=round(float(np.median(sharpness)), 2),
                   brightness=round(float(np.mean(brightness)), 2), visual_fps=round(rate, 5),
                   face_coverage_pct=round(100 * sum(bool(f["faces"]) for f in frames) / len(frames), 2),
                   eye_seconds=round(eye_seconds, 3), blink_candidates=blinks if eye_seconds else None,
                   blink_candidates_per_min=round(60 * blinks / eye_seconds, 2) if eye_seconds >= 10 else None)
    return {"segments": segments, "frames": frames, "tracks": tracker.tracks,
            "quality": quality, "events": events}
