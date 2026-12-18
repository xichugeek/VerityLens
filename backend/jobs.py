"""One durable, single-machine queue. Store metadata separately from evidence files."""
import json
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from . import media, models, multimodal, semantics, cloud


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write(path, obj):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf8")
    temp.replace(path)


class StopJob(Exception):
    pass


class Queue:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.db = self.root / "index.sqlite"
        self.lock = threading.Condition()
        self.closing = False
        self.active = None
        self.worker = threading.Thread(target=self.run, name="verity-worker", daemon=True)

    def sql(self, query, values=()):
        with closing(sqlite3.connect(self.db, timeout=10)) as connection, connection:
            return connection.execute(query, values).fetchall()

    def start(self):
        self.root.mkdir(parents=True, exist_ok=True)
        self.sql("CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        for entry in self.all():
            if entry["status"] in ("running", "queued", "paused"):
                if entry.get("external_started"):
                    self.update(entry["id"], status="failed", error="Interrupted external call. Check billing before retrying.")
                elif entry["status"] == "running":
                    self.update(entry["id"], status="queued", stage="queued")
        self.worker.start()

    def stop(self):
        with self.lock:
            self.closing = True
            self.lock.notify_all()
        self.worker.join()

    def all(self):
        return [json.loads(r[0]) for r in self.sql("SELECT data FROM jobs ORDER BY rowid DESC")]

    def get(self, job):
        rows = self.sql("SELECT data FROM jobs WHERE id=?", (job,))
        if not rows:
            raise HTTPException(404, "Unknown job")
        return json.loads(rows[0][0])

    def add(self, job, **fields):
        entry = dict(id=job, created_at=datetime.now(timezone.utc).isoformat(), status="queued",
                     stage="queued", progress=0, has_preview=False, error=None, duration=None,
                     external_started=False, **fields)
        with self.lock:
            self.sql("INSERT INTO jobs VALUES (?,?)", (job, json.dumps(entry)))
            self.lock.notify_all()
        return entry

    def update(self, job, **fields):
        with self.lock:
            entry = {**self.get(job), **fields}
            self.sql("UPDATE jobs SET data=? WHERE id=?", (json.dumps(entry), job))
            self.lock.notify_all()
            return entry

    def report(self, job):
        entry = self.get(job)
        folder = self.root / job
        if not entry["has_preview"]:
            raise HTTPException(409, "Preview is not ready")
        media_info = read(folder / "media.json")
        draft = dict(cues=[], claims=[], conflicts=[], checks=[], coverage=0, repetitions=[])
        if (folder / "analysis.json").exists():
            draft.update(read(folder / "analysis.json"))
        if "truth_summary" not in draft:
            draft.update(multimodal.fuse(media_info, draft))
        return {**entry, "media": media_info, **draft}

    def control(self, job, command, replacement=None):
        with self.lock:
            old = self.get(job)
            state = old["status"]
            busy = self.active == job
            if command == "pause" and state in ("queued", "running"):
                if state == "running" and old["stage"] in ("transcribe", "landmarks", "model"):
                    raise HTTPException(409, "External requests cannot be paused. Use cancel.")
                return self.update(job, status="paused")
            if command == "resume" and state == "paused":
                return self.update(job, status="running" if busy else "queued")
            if command == "cancel" and state in ("queued", "running", "paused"):
                return self.update(job, status="canceled")
            if not busy and state in ("failed", "canceled", "completed"):
                folder = self.root / job
                if command == "delete":
                    if folder.is_dir():
                        shutil.rmtree(folder)
                    self.sql("DELETE FROM jobs WHERE id=?", (job,))
                    return {"deleted": job}
                if command == "reanalyze" and isinstance(replacement, dict) and old["has_preview"]:
                    changes = dict(
                        online=bool(replacement.get("online", old.get("online", False))),
                        open_verify=bool(replacement.get("open_verify", old.get("open_verify", False))),
                        mode="local", transcribe=False, landmarks=False, external_started=False,
                    )
                    (folder / "analysis.json").unlink(missing_ok=True)
                    return self.update(job, status="queued", stage="queued", progress=0, error=None, **changes)
                if replacement is not None or (command == "retry" and state != "completed"):
                    changes = {}
                    if replacement is not None:
                        write(folder / "cues.json", replacement)
                        changes.update(has_subtitles=True, transcript_source="import")
                    if replacement is not None or old["mode"] != "local" or old.get("transcribe") or old.get("landmarks"):
                        changes.update(mode="local", transcribe=False, landmarks=False, external_started=False)
                    (folder / "analysis.json").unlink(missing_ok=True)
                    return self.update(job, status="queued", stage="queued", progress=0, error=None, **changes)
            raise HTTPException(409, "Action unavailable in the current state. Wait for processing to stop.")

    def run(self):
        while True:
            with self.lock:
                if self.closing:
                    return
                job = next((x["id"] for x in reversed(self.all()) if x["status"] == "queued"), None)
                if job is None:
                    self.lock.wait()
                    continue
                self.active = job
                self.update(job, status="running")
            try:
                self.process(job)
            except StopJob:
                pass
            except Exception as exc:
                with self.lock:
                    if self.get(job)["status"] != "canceled":
                        msg = str(exc)[:300] if isinstance(exc, ValueError) else f"Processing failed ({type(exc).__name__})."
                        self.update(job, status="failed", error=msg)
            finally:
                with self.lock:
                    self.active = None
                    self.lock.notify_all()

    def process(self, job):
        folder = self.root / job
        entry = self.get(job)
        last = 0.
        previous = ""

        def progress(pct, stage, force=False):
            nonlocal last, previous
            with self.lock:
                now = time.monotonic()
                if not force and now-last < .18 and previous == stage and not self.closing:
                    return
                state = self.get(job)["status"]
                while state == "paused" and not self.closing:
                    self.lock.wait()
                    state = self.get(job)["status"]
                if self.closing or state == "canceled":
                    raise StopJob()
                last, previous = now, stage
                self.update(job, progress=min(99, int(pct)), stage=stage)

        if entry["has_preview"]:
            info = read(folder / "media.json")
        else:
            info = media.analyze(folder / "source", folder, lambda p, s: progress(p * .72, s if s != "complete" else "vision"))
            write(folder / "media.json", info)
            self.update(job, has_preview=True, duration=info["duration"])
        speech = entry["transcribe"] and not entry["has_subtitles"]
        vision = entry.get("landmarks") and "landmarks" not in info
        if speech or vision:
            if speech and not info["has_audio"]:
                raise ValueError("No audio stream. No cloud runtime started.")
            stage = "landmarks" if vision else "transcribe"
            fps = min(info["fps"], 10, 1200 / info["duration"]) if vision else None
            progress(73, stage, True)
            self.update(job, external_started=True)
            cloud.transcribe(folder, lambda note: self.update(job, cloud_note=note),
                             lambda: self.closing or self.get(job)["status"] == "canceled",
                             speech=speech, vision_rate=fps)
            progress(83, stage, True)
            if vision:
                from .landmarks import attach
                attach(info, read(folder / "landmarks.json"), fps)
                write(folder / "media.json", info)
        if speech:
            parsed = semantics.parse_subtitles(folder / "transcript.json")
            write(folder / "cues.json", parsed)
            self.update(job, has_subtitles=True, transcript_source="faster-whisper/large-v3-turbo")
        progress(84, "language", True)
        raw = read(folder / "cues.json") if (folder / "cues.json").is_file() else []
        cues = media.assign_speakers([dict(c) for c in raw], info)
        result = semantics.analyze(cues, info["duration"], online=entry["online"], pauses=info["pauses"],
                                   automatic_asr=entry["transcribe"],
                                   open_verify=bool(entry.get("open_verify")),
                                   progress=lambda p, s: progress(84+p*.12, s))
        result.update(multimodal.fuse(info, result))
        write(folder / "analysis.json", result)
        if entry["mode"] != "local":
            progress(97, "model", True)
            self.update(job, external_started=True)
            result["enhancement"] = models.enhance(entry["mode"], raw, (folder / "approval").read_text())
            write(folder / "analysis.json", result)
        with self.lock:
            progress(99, "complete", True)
            self.update(job, status="completed", progress=100, stage="complete")
