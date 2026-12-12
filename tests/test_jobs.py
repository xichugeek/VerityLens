"""Loopback-free FastAPI integration tests with the real queue, SQLite and FFmpeg."""
from __future__ import annotations

import hashlib
import subprocess
import threading

import pytest
from fastapi.testclient import TestClient

from backend import cloud, media, models, semantic_sources
from backend.main import app


EN = b"1\n00:00:00,500 --> 00:00:02,500\nThe capital of France is Paris.\n"
ZH = "WEBVTT\n\n00:01.000 --> 00:02.750\n法国的首都是里昂。\n".encode()


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    folder = tmp_path / "local"
    monkeypatch.setenv("VERITY_DATA", str(folder))
    calls = []

    def unexpected(*args, **kwargs):
        calls.append(True)
        raise AssertionError("Unexpected outbound service in offline queue test")

    monkeypatch.setattr(cloud, "transcribe", unexpected)
    monkeypatch.setattr(models, "enhance", unexpected)
    monkeypatch.setattr(semantic_sources, "_fetch", unexpected)
    yield folder
    assert not calls


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    file = tmp_path_factory.mktemp("fixture") / "sample.mp4"
    subprocess.run([media._binary("ffmpeg"), "-v", "error", "-nostdin", "-filter_threads", "1",
                    "-f", "lavfi", "-i", "testsrc2=size=256x144:rate=12:d=4",
                    "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000:duration=4",
                    "-c:v", "libx264", "-threads", "2", "-c:a", "aac", str(file)],
                   check=True, timeout=30)
    return file.read_bytes()


def upload(client, clip, name="test.mp4", subtitles=None):
    files = {"file": (name, clip, "video/mp4")}
    if subtitles is not None:
        files["subtitles"] = subtitles
    result = client.post("/api/jobs", data={"project": " Offline project "}, files=files)
    assert result.status_code == 201, result.text
    assert result.json()["status"] == "queued"
    return result.json()["id"]


def terminal(client, job, expected="completed"):
    """Wait for both the durable state and release of the active worker."""
    queue = app.state.queue
    with queue.lock:
        assert queue.lock.wait_for(lambda: queue.active != job and
                                   queue.get(job)["status"] in {"failed", "completed", "canceled"},
                                   timeout=20), queue.get(job)
    row = client.get(f"/api/jobs/{job}").json()
    assert row["status"] == expected, row
    return row


def gate_stage(monkeypatch, stage):
    """Hold one real processing step to send controls without racing a short clip."""
    original = media.analyze
    entered, release = threading.Event(), threading.Event()

    def analyze(source, out, progress):
        def checkpoint(percent, current):
            if current == stage and not entered.is_set():
                entered.set()
                assert release.wait(10), "Timed out waiting for test control action"
            progress(percent, current)
        return original(source, out, checkpoint)

    monkeypatch.setattr(media, "analyze", analyze)
    return entered, release


def test_offline_upload_private_files_ranges_and_deletion(client, clip, isolated_storage):
    job = upload(client, clip, "../private/采访.mp4")
    url = f"/api/jobs/{job}"
    row = terminal(client, job)
    assert row["name"] == "采访.mp4" and row["project"] == "Offline project"
    assert row["sha256"] == hashlib.sha256(clip).hexdigest()
    assert row["progress"] == 100 and row["mode"] == "local"
    assert not row["online"] and not row["transcribe"] and not row["external_started"]
    assert not row["has_subtitles"] and row["has_preview"]
    assert (isolated_storage / job / "source").read_bytes() == clip
    assert not (isolated_storage.parent / "private").exists()
    report = client.get(url + "/report").json()
    assert report["coverage"] == 0 and report["claims"] == report["cues"] == report["checks"] == []
    assert report["media"]["quality"]["pitch_median_hz"] == pytest.approx(220, abs=2)
    poster = report["media"]["segments"][0]["thumbnail"]
    assert client.get(f"{url}/files/{poster}").content.startswith(b"\xff\xd8")
    partial = client.get(url + "/files/preview.mp4", headers={"Range": "bytes=0-63"})
    assert partial.status_code == 206 and len(partial.content) == 64
    assert partial.headers["content-range"].startswith("bytes 0-63/")
    assert partial.headers["cache-control"] == "no-store"
    assert partial.headers["x-content-type-options"] == "nosniff"
    for filename in ("source", "index.sqlite", "analysis.json", "media.json", "key-99999.jpg"):
        assert client.get(f"{url}/files/{filename}").status_code == 404
    assert client.post(url + "/retry").status_code == 409
    assert client.delete(url).json() == {"deleted": job}
    assert not (isolated_storage / job).exists()
    assert client.get(url).status_code == 404
    assert client.get("/api/jobs").json() == []


def test_bilingual_compare_and_subtitle_replacement(client, clip, isolated_storage):
    first = upload(client, clip, "Paris.mp4", ("a.srt", EN))
    second = upload(client, clip, "Lyon.mp4", ("b.vtt", ZH))
    for job in (first, second):
        assert terminal(client, job)["transcript_source"] == "import"
        report = client.get(f"/api/jobs/{job}/report").json()
        assert len(report["claims"]) == len(report["checks"]) == 1
        assert report["checks"][0]["status"] == "insufficient"
        assert report["checks"][0]["sources"] == []
    result = client.post("/api/compare", json={"ids": [first, second]})
    assert result.status_code == 200
    conflict, = result.json()["conflicts"]
    assert conflict["relation"] == "capital"
    assert [(conflict[side]["video_id"], conflict[side]["start"]) for side in ("first", "second")] == [
        (first, 0.5), (second, 1.0)]
    assert client.post("/api/compare", json={"ids": [first, first]}).status_code == 422
    assert client.post("/api/compare", json={"ids": [second, "missing"]}).status_code == 404
    preview = isolated_storage / second / "preview.mp4"
    before = preview.stat().st_mtime_ns
    updated = client.post(f"/api/jobs/{second}/subtitles", files={"subtitles": ("c.srt", EN)})
    assert updated.status_code == 200 and updated.json()["status"] == "queued"
    terminal(client, second)
    assert preview.stat().st_mtime_ns == before
    assert client.post("/api/compare", json={"ids": [first, second]}).json()["conflicts"] == []


def test_pause_resume_cancel_and_retry_on_real_worker(client, clip, monkeypatch):
    entered, release = gate_stage(monkeypatch, "normalize")
    audio, proceed = gate_stage(monkeypatch, "audio")
    job = upload(client, clip)
    url = f"/api/jobs/{job}"
    try:
        assert entered.wait(10)
        assert client.post(url + "/pause").json()["status"] == "paused"
        release.set()
        other = upload(client, clip, "queued.mp4")
        later = f"/api/jobs/{other}"
        assert client.post(later + "/pause").json()["status"] == "paused"
        assert client.get(later + "/report").status_code == 409
        assert client.post(later + "/resume").json()["status"] == "queued"
        assert client.post(later + "/cancel").json()["status"] == "canceled"
        assert not audio.is_set() and client.get(url).json()["status"] == "paused"
        assert client.post(url + "/resume").json()["status"] == "running"
        assert audio.wait(10)
        assert client.delete(url).status_code == 409
        assert client.post(url + "/cancel").json()["status"] == "canceled"
    finally:
        release.set()
        proceed.set()
    terminal(client, job, "canceled")
    assert client.post(url + "/retry").json()["status"] == "queued"
    assert terminal(client, job)["has_preview"]
    assert terminal(client, other, "canceled")["progress"] == 0
    assert client.delete(later).status_code == 200


def test_paused_state_survives_server_restart(clip, monkeypatch):
    entered, release = gate_stage(monkeypatch, "normalize")
    with TestClient(app) as first:
        job = upload(first, clip)
        url = f"/api/jobs/{job}"
        try:
            assert entered.wait(10)
            assert first.post(url + "/pause").json()["status"] == "paused"
        finally:
            release.set()
    with TestClient(app) as second:
        assert second.get(url).json()["status"] == "paused"
        assert second.post(url + "/resume").json()["status"] == "queued"
        assert terminal(second, job)["has_preview"]
    with TestClient(app) as third:
        assert third.get(url).json()["status"] == "completed"
        assert third.get(url + "/report").json()["media"]["duration"] == pytest.approx(4, abs=0.05)


def test_unreadable_media_does_not_block_next_job(client, clip):
    bad = upload(client, b"not-a-video")
    url = f"/api/jobs/{bad}"
    failure = terminal(client, bad, "failed")
    assert failure["error"] and not failure["has_preview"]
    assert client.get(url + "/files/preview.mp4").status_code == 404
    assert client.get(url + "/report").status_code == 409
    assert client.post(url + "/retry").json()["error"] is None
    good = upload(client, clip)
    terminal(client, bad, "failed")
    terminal(client, good)
    assert client.post("/api/compare", json={"ids": [bad, good]}).status_code == 409
    assert client.delete(url).status_code == 200


def test_reject_invalid_subtitles_upload_types_and_empty_files(client, clip, isolated_storage):
    for attachment in (("bad.txt", EN), ("bad.srt", b"no timecodes"),
                       ("bad.vtt", b"00:04 --> 00:03\nBad range"),
                       ("bad.json", b'[{"start":0,"end":1e999,"text":"invalid"}]')):
        rejected = client.post("/api/jobs", files={"file": ("test.mp4", clip), "subtitles": attachment})
        assert rejected.status_code == 422
    assert client.post("/api/jobs", files={"file": ("bad.zip", clip)}).status_code == 415
    assert client.post("/api/jobs", files={"file": ("empty.mp4", b"")}).status_code == 422
    assert client.get("/api/jobs").json() == []
    assert not [p for p in isolated_storage.iterdir() if p.is_dir()]


def test_local_origin_and_request_limits(client, clip):
    assert client.get("/api/jobs", headers={"Host": "foreign.invalid"}).status_code == 400
    for headers in ({"Origin": "https://foreign.invalid"}, {"Sec-Fetch-Site": "cross-site"}):
        assert client.post("/api/jobs", files={"file": ("test.mp4", clip)}, headers=headers).status_code == 403
    assert client.post("/api/jobs", headers={"Content-Length": str(1 << 60)}, content=b"x").status_code == 413
    local = {"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765"}
    assert client.get("/api/jobs", headers=local).json() == []
    assert client.get("/api/jobs", headers={**local, "Origin": "http://127.0.0.1:7777"}).status_code == 403
