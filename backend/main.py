from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import cloud, models, semantics, exports
from .jobs import Queue, write

ROOT = Path(__file__).resolve().parents[1]
LIMIT = int(os.getenv("VERITY_MAX_MIB", "8192")) * 1024 ** 2
TEXT_LIMIT = 12 * 1024 ** 2


@asynccontextmanager
async def lifetime(app):
    app.state.queue = Queue(os.getenv("VERITY_DATA", ROOT / "data"))
    app.state.queue.start()
    try:
        yield
    finally:
        app.state.queue.stop()


app = FastAPI(title="VerityLens", version="0.2.0", lifespan=lifetime, docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    is_api = request.url.path.startswith(("/api/", "/openapi.json"))
    if is_api and origin and origin not in {f"http://{request.headers.get('host')}",
                                           f"https://{request.headers.get('host')}"}:
        return JSONResponse({"detail": "Cross-site access disabled"}, 403)
    if is_api and request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Cross-site access disabled"}, 403)
    size = request.headers.get("content-length")
    if request.method in ("POST", "PUT", "PATCH") and size is None:
        return JSONResponse({"detail": "Content-Length required"}, 411)
    if size and (not size.isdigit() or int(size) > LIMIT + TEXT_LIMIT + 65536):
        return JSONResponse({"detail": "Upload too large"}, 413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'none'; object-src 'none'")
    return response


@app.exception_handler(ValueError)
async def invalid(request, error):
    return JSONResponse({"detail": str(error)[:320]}, 422)


@app.get("/api/health")
def health():
    return {"status": "ok", "version": app.version}


def _ytdlp_bin() -> str | None:
    venv_bin = Path(sys.executable).resolve().parent / ("yt-dlp.exe" if os.name == "nt" else "yt-dlp")
    if venv_bin.is_file():
        return str(venv_bin)
    return shutil.which("yt-dlp")


def _safe_public_url(raw: str) -> str:
    url = raw.strip()
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Use a valid public HTTPS video URL.")
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("Local or private network URLs are not permitted.")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("Private IP addresses are not permitted.")
    except ValueError as exc:
        if "not permitted" in str(exc):
            raise
    return url


@app.get("/api/config")
def config():
    return dict(modes=models.modes(), colab_available=bool(cloud.configuration()),
                url_import_available=bool(_ytdlp_bin()),
                transcription="XichuColab · Faster-Whisper large-v3-turbo", max_mib=LIMIT // 1024**2)


@app.get("/api/transcription", response_class=HTMLResponse)
def instructions():
    return exports.guide()


def parse(upload):
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in {".srt", ".vtt", ".json"}:
        raise ValueError("Expected SRT, WebVTT or timed JSON")
    raw = upload.file.read(TEXT_LIMIT + 1)
    if len(raw) > TEXT_LIMIT:
        raise HTTPException(413, "Subtitle limit 12 MiB")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / ("subtitles" + suffix)
        path.write_bytes(raw)
        cues = semantics.parse_subtitles(path)
        if not cues:
            raise ValueError("No usable timed text")
        return cues


@app.post("/api/quote")
def quote(mode: str = Form(), subtitles: UploadFile = File()):
    return models.quote(mode, parse(subtitles))


@app.get("/api/jobs")
def jobs():
    return app.state.queue.all()


@app.post("/api/jobs", status_code=201)
def create(file: UploadFile = File(), subtitles: UploadFile | None = File(None),
           project: str = Form("默认项目", max_length=100), online: bool = Form(False),
           open_verify: bool = Form(False),
           mode: Literal["local", "astra", "gemini", "custom"] = Form("local"),
           confirm_cost: str = Form(""), transcribe: bool = Form(False), landmarks: bool = Form(False)):
    name = (file.filename or "").replace("\\", "/").split("/")[-1]
    if Path(name).suffix.lower() not in {".mp4", ".mov", ".webm", ".mkv"}:
        raise HTTPException(415, "Expected MP4, MOV, MKV or WebM")
    if (transcribe and subtitles) or ((transcribe or landmarks) and (not cloud.configuration() or mode != "local")):
        raise ValueError("Select configured Colab separately from timed text and paid review.")
    cues = parse(subtitles) if subtitles else []
    approval = models.consume(confirm_cost, mode, cues) if mode != "local" else ""
    job = uuid.uuid4().hex
    folder = app.state.queue.root / job
    folder.mkdir()
    try:
        digest = hashlib.sha256()
        with (folder / "source").open("wb") as dest:
            while chunk := file.file.read(1024**2):
                digest.update(chunk)
                dest.write(chunk)
                if dest.tell() > LIMIT:
                    raise HTTPException(413, "Video too large")
            if not dest.tell():
                raise ValueError("Empty video")
        if cues:
            write(folder / "cues.json", cues)
        if approval:
            (folder / "approval").write_text(approval)
        return app.state.queue.add(job, name=name[:250], project=project.strip() or "默认项目",
                                   sha256=digest.hexdigest(), online=online, open_verify=open_verify,
                                   mode=mode, transcribe=transcribe,
                                   landmarks=landmarks, has_subtitles=bool(cues),
                                   transcript_source="import" if cues else None)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


class UrlImport(BaseModel):
    url: str = Field(min_length=10, max_length=2048)
    project: str = Field("默认项目", max_length=100)
    online: bool = False
    open_verify: bool = True
    transcribe: bool = False
    landmarks: bool = False
    fetch_subtitles: bool = True
    clip_seconds: int | None = Field(default=None, ge=30, le=3600)


@app.post("/api/jobs/url", status_code=201)
def create_from_url(payload: UrlImport):
    ytdlp = _ytdlp_bin()
    if not ytdlp:
        raise ValueError("yt-dlp is not installed on this machine. Install yt-dlp to import URLs.")
    url = _safe_public_url(payload.url)
    if (payload.transcribe or payload.landmarks) and not cloud.configuration():
        raise ValueError("XichuColab is not configured for cloud transcription or landmarks.")
    job = uuid.uuid4().hex
    folder = app.state.queue.root / job
    folder.mkdir()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            from .media import _binary
            ffmpeg_dir = str(Path(_binary("ffmpeg")).resolve().parent)
            cmd = [
                ytdlp, "--no-playlist", "--no-warnings",
                "--ffmpeg-location", ffmpeg_dir,
                "-f", "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720][ext=mp4]/b[height<=720]/best",
                "--merge-output-format", "mp4",
                "--print-json",
                "-o", str(tmp_path / "video.%(ext)s"),
            ]
            if payload.fetch_subtitles and not payload.transcribe:
                cmd += ["--write-subs", "--write-auto-subs", "--sub-langs", "en,zh-Hans,zh", "--sub-format", "vtt/srt"]
            if payload.clip_seconds:
                cmd += ["--download-sections", f"*0-{payload.clip_seconds}"]
            cmd.append(url)
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout or "Download failed").strip().splitlines()[-1]
                raise ValueError(f"Video download failed: {detail[:220]}")
            info_line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.strip().startswith("{")), "{}")
            meta = json.loads(info_line) if info_line.startswith("{") else {}
            video_file = next(
                (p for p in sorted(tmp_path.glob("video.*")) if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}),
                None,
            )
            if not video_file or not video_file.is_file():
                raise ValueError("No compatible video file downloaded from URL.")
            digest = hashlib.sha256()
            with video_file.open("rb") as src, (folder / "source").open("wb") as dest:
                while chunk := src.read(1024**2):
                    digest.update(chunk)
                    dest.write(chunk)
                    if dest.tell() > LIMIT:
                        raise HTTPException(413, "Downloaded video too large")
            cues = []
            if payload.fetch_subtitles and not payload.transcribe:
                sub_file = next((p for p in sorted(tmp_path.glob("video.*")) if p.suffix.lower() in {".vtt", ".srt"}), None)
                if sub_file:
                    try:
                        cues = semantics.parse_subtitles(sub_file)
                    except ValueError:
                        cues = []
            if cues:
                write(folder / "cues.json", cues)
            title = str(meta.get("title") or urlparse(url).path.strip("/") or "url-video").strip()
            safe_title = re.sub(r'[\\/:*?"<>|]+', " ", title).strip()[:200] + ".mp4"
            return app.state.queue.add(
                job, name=safe_title, project=payload.project.strip() or "默认项目",
                sha256=digest.hexdigest(), online=payload.online, open_verify=payload.open_verify,
                mode="local", transcribe=payload.transcribe and not cues,
                landmarks=payload.landmarks, has_subtitles=bool(cues),
                transcript_source="url_captions" if cues else None,
                source_url=url,
            )
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


class ReanalyzeRequest(BaseModel):
    online: bool = True
    open_verify: bool = True


@app.post("/api/jobs/{job}/reanalyze")
def reanalyze(job: str, body: ReanalyzeRequest):
    return app.state.queue.control(job, "reanalyze", body.model_dump())


@app.get("/api/jobs/{job}")
def metadata(job: str):
    return app.state.queue.get(job)


@app.get("/api/jobs/{job}/report")
def report(job: str):
    return app.state.queue.report(job)


@app.get("/api/jobs/{job}/files/{filename}")
def media(job: str, filename: str):
    item = metadata(job)
    if not item["has_preview"] or not re.fullmatch(r"preview\.mp4|key-\d+\.jpg", filename):
        raise HTTPException(404, "Unknown asset")
    path = app.state.queue.root / job / filename
    if not path.is_file():
        raise HTTPException(404, "Asset unavailable")
    return FileResponse(path)


@app.post("/api/jobs/{job}/subtitles")
def replace(job: str, subtitles: UploadFile = File()):
    return app.state.queue.control(job, "replace", parse(subtitles))


@app.post("/api/jobs/{job}/{action}")
def control(job: str, action: Literal["pause", "resume", "cancel", "retry"]):
    return app.state.queue.control(job, action)


@app.delete("/api/jobs/{job}")
def delete(job: str):
    return app.state.queue.control(job, "delete")


class Comparison(BaseModel):
    ids: list[str] = Field(min_length=2, max_length=12)


@app.post("/api/compare")
def compare(group: Comparison):
    rows = []
    for job in dict.fromkeys(group.ids):
        item = metadata(job)
        if item["status"] != "completed":
            raise HTTPException(409, "Select completed reports")
        path = app.state.queue.root / job / "analysis.json"
        rows.append({**item, "claims": json.loads(path.read_text(encoding="utf8"))["claims"]})
    if len(rows) < 2:
        raise ValueError("Choose at least two distinct videos")
    return {"conflicts": semantics.compare(rows)}


@app.get("/api/jobs/{job}/export/{kind}")
def export(request: Request, job: str, kind: Literal["json", "html", "pdf"], lang: str = "zh"):
    data = report(job)
    if data["status"] != "completed":
        raise HTTPException(409, "Analysis is incomplete")
    headers = {"Content-Disposition": f'attachment; filename="VerityLens-{job[:8]}.{kind}"'}
    if kind == "json":
        return JSONResponse(data, headers=headers)
    port = request.url.port or 8765
    html = exports.document(data, lang == "en", port)
    if kind == "html":
        return HTMLResponse(html, headers=headers)
    return Response(exports.pdf(html), media_type="application/pdf", headers=headers)


if (ROOT / "frontend/dist/index.html").is_file():
    app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True))
