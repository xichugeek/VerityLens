"""Local, bounded media processing. Only the supplied local file is opened."""
from __future__ import annotations

import json
import math
import os
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path
from time import monotonic
from typing import Callable

import psutil

from .media_audio import analyze_audio, assign_speakers
from .media_vision import analyze_video

__all__ = ["analyze", "assign_speakers", "extract_audio", "probe"]
Progress = Callable[[int, str], None]
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_INPUT = ["-protocol_whitelist", "file", "-format_whitelist",
          "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm"]


def _binary(name: str) -> str:
    local = Path(__file__).resolve().parents[1] / ".tools" / "ffmpeg" / "bin" / f"{name}.exe"
    return os.environ.get(f"{name.upper()}_BIN") or (str(local) if local.is_file() else name)


def _number(value, default: float = 0.0) -> float:
    try:
        n = float(value)
    except (ValueError, TypeError):
        return default
    return n if math.isfinite(n) else default


def _ratio(value, default: float) -> float:
    try:
        n = float(Fraction(str(value).replace(":", "/")))
    except (ValueError, ZeroDivisionError, OverflowError):
        return default
    return n if 0 < n < 1000 else default


def probe(source: Path) -> dict:
    """Read only media timing and geometry. Never copy arbitrary container tags."""
    command = [_binary("ffprobe"), "-v", "error", *_INPUT, "-show_entries",
               "format=format_name,duration,start_time:stream=index,codec_type,codec_name,profile,"
               "start_time,duration,width,height,avg_frame_rate,r_frame_rate,pix_fmt,"
               "sample_aspect_ratio,sample_rate,channels:stream_disposition=attached_pic:"
               "stream_side_data=rotation", "-of", "json", "-i", str(source.resolve())]
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                stdin=subprocess.DEVNULL, timeout=40, check=True,
                                creationflags=_NO_WINDOW)
        data = json.loads(result.stdout)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError) as exc:
        raise ValueError("Unreadable video. Use a valid MP4, MOV, MKV or WebM file.") from exc
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    if not video or min(video.get("width", 0), video.get("height", 0)) < 2:
        raise ValueError("No decodable video track.")
    if video["width"] * video["height"] > 8192 * 4320 or max(video["width"], video["height"]) > 8192:
        raise ValueError("Input resolution exceeds the 8K processing limit.")
    fmt = data.get("format", {})
    start = _number(fmt.get("start_time"))
    duration = _number(fmt.get("duration")) or _number(video.get("duration"))
    if duration <= 0:
        raise ValueError("Video must have a finite, readable duration.")
    if duration > _number(os.getenv("VERITY_MAX_DURATION_S"), 86400):
        raise ValueError("Input exceeds VERITY_MAX_DURATION_S (default 24 hours).")
    rate = _ratio(video.get("avg_frame_rate"), _ratio(video.get("r_frame_rate"), 30.0))
    rotation = next((s["rotation"] for s in video.get("side_data_list", []) if "rotation" in s), 0)
    return {
        "duration": duration, "width": video["width"], "height": video["height"],
        "fps": round(rate, 6), "has_audio": bool(audio), "video_stream": video["index"],
        "video_codec": video.get("codec_name"), "audio_codec": audio.get("codec_name"),
        "audio_sample_rate": int(audio.get("sample_rate", 0)) or None,
        "audio_channels": audio.get("channels"), "audio_profile": audio.get("profile"), "rotation": rotation,
        "pixel_format": video.get("pix_fmt"), "pixel_aspect": _ratio(video.get("sample_aspect_ratio"), 1),
        "video_offset": round(_number(video.get("start_time"), start) - start, 6),
        "audio_offset": round(_number(audio.get("start_time"), start) - start, 6) if audio else None,
    }


@contextmanager
def _pipe(options: list[str], progress: Progress):
    """Kill FFmpeg on cancellation and suspend it if the progress callback pauses."""
    with tempfile.TemporaryFile() as errors:
        command = [_binary("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error",
                   "-y", "-threads", "4", "-filter_threads", "2", *options]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors,
                              stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW) as process:
            child = psutil.Process(process.pid)
            lock = threading.Lock()
            done = threading.Event()
            suspended = paused = False
            last = monotonic()

            def watchdog():
                nonlocal suspended
                while not done.wait(0.25):
                    with lock:
                        try:
                            if paused and not suspended and monotonic() - last > 0.2:
                                child.suspend()
                                suspended = True
                            elif not paused and monotonic() - last > 120:
                                process.kill()  # No output or progress for two minutes.
                                return
                        except psutil.NoSuchProcess:
                            return

            def notify(percent: int, stage: str):
                nonlocal last, paused, suspended
                if monotonic() - last < 0.2:
                    return
                with lock:
                    paused = True
                    last = monotonic()
                try:
                    progress(percent, stage)
                finally:
                    with lock:
                        if suspended:
                            try:
                                child.resume()
                            except psutil.NoSuchProcess:
                                pass
                            suspended = False
                        paused = False
                        last = monotonic()

            guard = threading.Thread(target=watchdog, daemon=True)
            guard.start()
            try:
                yield process.stdout, notify
                if process.wait(timeout=20) != 0:
                    errors.seek(0)
                    details = errors.read(512).decode("utf-8", "replace")
                    raise ValueError("FFmpeg could not process the media. " + details)
            finally:
                done.set()
                guard.join()
                if process.poll() is None:
                    process.kill()
                    process.wait()


def _geometry(info: dict) -> tuple[int, int]:
    w, h = info["width"] * info["pixel_aspect"], info["height"]
    if abs(info["rotation"]) % 180 == 90:
        w, h = h, w
    scale = min(1.0, 1920 / max(w, h), 1080 / min(w, h))
    return tuple(max(2, 2 * round(side * scale / 2)) for side in (w, h))


def _normalize(source: Path, output: Path, info: dict, progress: Progress):
    w, h = _geometry(info)
    # H.264 streams already suitable for the browser can skip lossy recompression.
    remux = (info["video_codec"] == "h264" and info["pixel_format"] == "yuv420p"
             and info["rotation"] == 0 and (w, h) == (info["width"], info["height"])
             and info["pixel_aspect"] == 1 and abs(info["video_offset"]) < 0.001)
    options = ["-progress", "pipe:1", "-nostats", "-copyts", "-start_at_zero",
               *_INPUT, "-i", str(source.resolve()), "-map", f"0:{info['video_stream']}",
               "-map_metadata", "-1", "-map_chapters", "-1", "-sn", "-dn"]
    if remux:
        options += ["-c:v", "copy"]
    else:
        filters = [f"scale={w}:{h}:flags=bicubic", "setsar=1"]
        if info["video_offset"] > 0.001:
            filters += ["setpts=PTS-STARTPTS", f"tpad=start_duration={info['video_offset']}:color=black"]
        options += ["-vf", ",".join(filters), "-fps_mode", "vfr", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "20",
                    "-threads", "4", "-force_key_frames", "expr:gte(t,n_forced*2)"]
    if (info["audio_codec"] == "aac" and info["audio_profile"] == "LC"
            and info["audio_sample_rate"] in (32000, 44100, 48000)
            and info["audio_channels"] in (1, 2) and abs(info["audio_offset"]) < 0.001):
        options += ["-map", "0:a:0", "-c:a", "copy"]
    elif info["has_audio"]:
        options += ["-map", "0:a:0", "-af", "aresample=async=1:first_pts=0",
                    "-c:a", "aac", "-ar", "48000", "-ac", "1" if info["audio_channels"] == 1 else "2",
                    "-b:a", "160k"]
    options += ["-movflags", "+faststart", "-f", "mp4", str(output)]
    with _pipe(options, progress) as (stream, notify):
        for line in stream:
            if line.startswith(b"out_time_us="):
                fraction = _number(line.split(b"=", 1)[1]) / 1e6 / info["duration"]
                notify(2 + min(32, max(0, int(fraction * 32))), "normalize")


def _audio_options(source: Path) -> list[str]:
    return ["-copyts", "-start_at_zero", *_INPUT, "-i", str(source.resolve()),
            "-map", "0:a:0", "-vn", "-sn", "-dn",
            "-ac", "1", "-ar", "16000", "-af", "aresample=async=1:first_pts=0",
            "-c:a", "pcm_s16le"]


def extract_audio(source: Path, destination: Path) -> None:
    """Export time-aligned 16 kHz mono PCM from preview.mp4, without network access."""
    options = [_binary("ffmpeg"), "-nostdin", "-loglevel", "error", "-y", *_audio_options(source),
               "-f", "wav", str(destination)]
    subprocess.run(options, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=1800, check=True, creationflags=_NO_WINDOW)


def analyze(source: Path, out: Path, progress: Progress) -> dict:
    """Create a browser preview and observations in a dedicated job directory."""
    out.mkdir(exist_ok=True, parents=True)
    progress(0, "probe")
    original = probe(source)
    preview = out / "preview.mp4"
    temp = out / "preview.partial.mp4"
    progress(2, "normalize")
    try:
        _normalize(source, temp, original, progress)
        meta = probe(temp)
        temp.replace(preview)
    finally:
        temp.unlink(missing_ok=True)

    duration = meta["duration"]
    progress(35, "audio")
    if meta["has_audio"]:
        with _pipe([*_audio_options(source), "-t", str(duration), "-f", "s16le", "pipe:1"],
                   progress) as (stream, notify):
            sound = analyze_audio(stream, duration, notify)
    else:
        sound = analyze_audio(None, duration, progress)

    progress(55, "vision")
    rate = min(meta["fps"], 12.0, 9000 / duration)
    w, h = meta["width"], meta["height"]
    scale = min(1.0, 544 / max(w, h))
    w, h = max(2, round(w * scale)), max(2, round(h * scale))
    options = [*_INPUT, "-i", str(preview), "-map", "0:v:0", "-an", "-sn", "-dn",
               "-t", str(duration),
               "-vf", f"fps={rate:.9f}:start_time=0:round=up:eof_action=pass,scale={w}:{h}:flags=area",
               "-pix_fmt", "bgr24", "-f", "rawvideo", "-threads", "1", "pipe:1"]
    with _pipe(options, progress) as (stream, notify):
        vision = analyze_video(stream, out, w, h, rate, duration, notify)
    quality = {**sound.pop("quality"), **vision.pop("quality"),
               "audio_sample_rate": original["audio_sample_rate"]}
    events = sorted(sound.pop("events") + vision.pop("events"), key=lambda event: event["time"])
    progress(100, "complete")
    return {"duration": duration, "width": meta["width"], "height": meta["height"],
            "fps": meta["fps"], "has_audio": meta["has_audio"], "source": original,
            "quality": quality, "events": events, **sound, **vision}
