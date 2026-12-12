"""Real FFmpeg fixtures. Run with VERITY_LONG_TEST=1 for the one-hour check."""
from __future__ import annotations

import io
import json
import os
import subprocess
import threading
import time
import wave

import cv2
import numpy as np
import psutil
import pytest

from backend.media import _binary, _pipe, analyze, assign_speakers, extract_audio, probe
from backend.media_audio import analyze_audio
from backend.media_vision import Tracker


def render(file, inputs, codecs):
    subprocess.run([_binary("ffmpeg"), "-y", "-nostdin", "-v", "error", *inputs,
                    *codecs, "-threads", "2", str(file)], check=True, timeout=120)
    return file


def check(file):
    updates = []
    output = file.parent / "analysis"
    result = analyze(file, output, lambda percentage, stage: updates.append(percentage))
    assert updates[0] == 0 and updates[-1] == 100 and updates == sorted(updates)
    assert result["frames"][0]["time"] == 0
    assert result["segments"][-1]["end"] == result["duration"]
    for part in result["segments"]:
        assert (output / part["thumbnail"]).read_bytes().startswith(b"\xff\xd8")
    preview = probe(output / "preview.mp4")
    assert preview["video_codec"] == "h264" and preview["pixel_format"] == "yuv420p"
    if result["has_audio"]:
        assert preview["audio_codec"] == "aac"
    json.dumps(result, allow_nan=False)
    return result


def test_mkv_delayed_audio_is_aligned_to_video(tmp_path):
    source = render(tmp_path / "音频 + offset.mkv",
                    ["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:d=4", "-itsoffset", "1",
                     "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=16000:duration=2.5"],
                    ["-c:v", "libx264", "-c:a", "pcm_s16le"])
    media = check(source)
    assert media["source"]["audio_offset"] == 1
    assert media["pauses"][0] == {"start": 0, "end": 1}
    assert media["quality"]["pitch_median_hz"] == pytest.approx(220, abs=2)
    assert media["quality"]["rms_db"] == pytest.approx(-22.53, abs=0.2)
    assert all(0 <= x <= 1 for x in media["waveform"])
    audio = tmp_path / "aligned.wav"
    extract_audio(tmp_path / "analysis" / "preview.mp4", audio)
    with wave.open(str(audio), "rb") as handle:
        assert handle.getframerate() == 16000 and handle.getnchannels() == 1
        samples = np.frombuffer(handle.readframes(handle.getnframes()), dtype="<i2")
        assert np.flatnonzero(abs(samples) > 500)[0] / 16000 == pytest.approx(1, abs=0.01)


def test_webm_video_start_preserved(tmp_path):
    source = render(tmp_path / "start.webm",
                    ["-itsoffset", "1", "-f", "lavfi", "-i", "color=c=red:size=160x90:r=24:d=2",
                     "-f", "lavfi", "-i", "sine=frequency=300:duration=3"],
                    ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-c:a", "libopus"])
    media = check(source)
    assert media["segments"][1]["start"] == pytest.approx(1, abs=0.1)
    assert media["quality"]["pitch_median_hz"] == pytest.approx(300, abs=3)
    assert not media["tracks"]
    assert media["quality"]["blink_candidates"] is None
    assert media["events"][0]["type"] == "scene"


@pytest.mark.parametrize("extension", ["mov", "mp4"])
def test_no_audio_and_short_clip(tmp_path, extension):
    source = render(tmp_path / f"one.{extension}",
                    ["-f", "lavfi", "-i", "color=c=blue:size=320x180:rate=25"],
                    ["-frames:v", "1", "-c:v", "mpeg4"])
    media = check(source)
    assert not media["has_audio"]
    assert media["waveform"] == media["audio"] == media["events"] == []
    assert media["quality"]["peak_db"] is None and len(media["frames"]) == 1


def test_malformed_input_and_playlists_are_rejected(tmp_path):
    for bad in (b"not video", b"#EXTM3U\n#EXTINF:5,\nexternal.ts\n", b"ffconcat version 1.0\nfile 'other.mp4'"):
        source = tmp_path / "bad.mp4"
        source.write_bytes(bad)
        with pytest.raises(ValueError, match="Unreadable"):
            check(source)
        assert not (tmp_path / "analysis" / "preview.mp4").exists()


def test_pause_resume_and_cancel_leave_no_ffmpeg_child():
    class Cancelled(Exception):
        pass

    pid = []

    def block(percent, stage):
        # CPU-bound null output avoids mistaking pipe backpressure for suspension.
        time.sleep(0.65)
        ffmpeg = [p for p in psutil.Process().children() if p.name().lower().startswith("ffmpeg")]
        stopped = [p for p in ffmpeg if p.status() == psutil.STATUS_STOPPED]
        assert stopped
        pid.append(stopped[0].pid)
        idle = stopped[0].cpu_times().user
        time.sleep(0.15)
        assert stopped[0].cpu_times().user == idle

    with pytest.raises(Cancelled):
        with _pipe(["-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=60:d=300",
                    "-f", "null", "-"], block) as (_, notify):
            time.sleep(0.25)
            notify(20, "vision")
            time.sleep(0.15)
            assert psutil.Process(pid[0]).status() != psutil.STATUS_STOPPED
            raise Cancelled
    assert not psutil.pid_exists(pid[0])


def harmonic_stack(f0, shape, seconds=3):
    """Analytic harmonics and broad resonances, no speech or voice generation."""
    t = np.arange(round(seconds * 16000)) / 16000
    phase = 2 * np.pi * f0 * t + 1.1 * np.sin(2 * np.pi * t)
    centers = [(620, 1250, 2450), (380, 2100, 3150)][shape]
    x = np.zeros_like(t)
    for k in range(1, int(5000 / f0)):
        gain = 0.025 + sum(np.exp(-0.5 * ((k * f0 - center) / 160) ** 2) for center in centers)
        x += gain * np.sin(k * phase)
    return x / np.max(np.abs(x))


def measure_signal(*blocks):
    x = np.concatenate(blocks)
    return analyze_audio(io.BytesIO((x * 16000).astype("<i2").tobytes()), len(x) / 16000, lambda *a: None)


def test_acoustic_grouping_does_not_override_existing_speaker():
    a, b = harmonic_stack(150, 0), harmonic_stack(180, 1)
    result = measure_signal(a, 0.5 * b, 0.2 * a)
    assert result["acoustic_grouping"]["status"] == "candidate_groups"
    assert [(r["group"], r["start"], r["end"]) for r in result["acoustic_groups"]] == [
        ("A", 0, 3), ("B", 3, 6), ("A", 6, 9)]
    cues = [{"start": 0, "end": 3}, {"start": 3, "end": 6}, {"start": 6, "end": 9, "speaker": "Z"},
            {"start": 1, "end": 5}]
    tagged = assign_speakers(cues, result)
    assert [x.get("speaker") for x in tagged] == ["A", "B", "Z", None]
    assert tagged[0]["speaker_source"] == "acoustic_cluster" and "speaker" not in cues[0]
    silence = analyze_audio(io.BytesIO(bytes(16000 * 2)), 1, lambda *a: None)
    assert silence["quality"]["pitch_median_hz"] is None
    assert silence["acoustic_groups"] == []


def test_acoustic_grouping_abstains_on_tones_and_single_or_ambiguous_cues():
    t = np.arange(3 * 16000) / 16000
    low, high = (np.sin(2 * np.pi * note * t) for note in (120, 205))
    a, b = harmonic_stack(150, 0), harmonic_stack(180, 1)
    for blocks, expected in (
        ((low, high, low), "insufficient_voicing"),
        ((a, 0.1 * a, a), "ambiguous_pitch"),
        ((a, harmonic_stack(150, 1), a), "ambiguous_pitch"),
        ((a, harmonic_stack(220, 0), a), "weak_envelope"),
        ((a, harmonic_stack(280, 0), a), "weak_envelope"),
        ((a, harmonic_stack(385, 0), a), "weak_envelope"),
        ((a, b), "insufficient_turns"),
        ((a, harmonic_stack(180, 0, 2), harmonic_stack(150, 1, 2), b), "unstable_envelope"),
    ):
        result = measure_signal(*blocks)
        assert result["acoustic_groups"] == []
        assert result["acoustic_grouping"]["status"] == expected


@pytest.mark.skipif(not os.getenv("VERITY_FACE_STILL"), reason="Optional local NASA astronaut test image")
def test_two_face_tracks_on_still():
    image = cv2.imread(os.environ["VERITY_FACE_STILL"], cv2.IMREAD_GRAYSCALE)
    assert image is not None and image.shape == (512, 512)
    gray = np.hstack([image[:250, 120:370]] * 2)
    tracker = Tracker(12)
    for index in range(6):
        faces = tracker.sample(gray, gray if index else None, np.zeros_like(gray) if index else None,
                               index / 12, False, lambda *a: None)
        assert sorted(face["id"] for face in faces) == [1, 2]
        assert all(face["roll_deg"] is not None and len(face["points"]) >= 6 for face in faces)


def benchmark(source):
    parent = psutil.Process()
    finished = threading.Event()
    memory = []

    def observe():
        while not finished.is_set():
            try:
                own = parent.memory_info().rss
                total = own + sum(p.memory_info().rss for p in parent.children(recursive=True))
                memory.append((own, total))
            except psutil.NoSuchProcess:
                pass
            finished.wait(0.05)

    started = time.monotonic()
    monitor = threading.Thread(target=observe, daemon=True)
    monitor.start()
    try:
        media = check(source)
    finally:
        finished.set()
        monitor.join()
    print(json.dumps({"fixture": source.name, "seconds": round(time.monotonic() - started, 2),
                      "frames": len(media["frames"]),
                      "peak_python_mib": round(max(m[0] for m in memory) / 2**20, 2),
                      "peak_tree_mib": round(max(m[1] for m in memory) / 2**20, 2),
                      "pauses": len(media["pauses"]), "segments": len(media["segments"]),
                      "json_bytes": len(json.dumps(media).encode())}))
    return media


@pytest.mark.skipif(os.getenv("VERITY_LONG_TEST") != "1", reason="Opt-in long fixture")
def test_one_hour_alignment_and_bounds(tmp_path):
    source = render(tmp_path / "one-hour.mp4",
                    ["-f", "lavfi", "-i", "color=c=0x112233:size=320x180:r=2:d=3600",
                     "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=16000:duration=3600"],
                    ["-af", "volume=enable='gte(mod(t,60),2)':volume=0",
                     "-c:v", "libx264", "-preset", "ultrafast", "-g", "20", "-c:a", "aac"])
    media = benchmark(source)
    assert 3599.9 <= media["duration"] <= 3600.1
    assert 7199 <= len(media["frames"]) <= 7201
    assert len(media["audio"]) <= 15000 and len(media["waveform"]) <= 24000
    assert len(media["segments"]) == 120
    assert len(media["pauses"]) == 60
    assert media["pauses"][-1]["start"] == pytest.approx(3542, abs=0.15)


@pytest.mark.skipif(os.getenv("VERITY_HD_TEST") != "1", reason="Opt-in 720p motion fixture")
def test_hd_motion_alignment_and_bounds(tmp_path):
    source = render(tmp_path / "motion-720p.mp4",
                    ["-filter_threads", "1", "-f", "lavfi", "-i", "testsrc2=size=1280x720:r=24:d=120",
                     "-f", "lavfi", "-i", "sine=frequency=186:sample_rate=48000:duration=120"],
                    ["-af", "volume=enable='gte(mod(t,10),8)':volume=0",
                     "-c:v", "libx264", "-preset", "ultrafast", "-g", "48", "-c:a", "aac"])
    media = benchmark(source)
    assert (media["width"], media["height"]) == (1280, 720)
    assert media["duration"] == pytest.approx(120, abs=0.05)
    assert len(media["frames"]) == 1440
    assert np.mean([f["motion"] for f in media["frames"]]) > 0.01
    assert len(media["pauses"]) == 12
    assert media["pauses"][-1]["start"] == pytest.approx(118, abs=0.1)
    assert media["quality"]["pitch_median_hz"] == pytest.approx(186, abs=2)
