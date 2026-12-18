"""XichuColab MCP bridge. Never read OAuth tokens or forward source video."""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import subprocess
import tomllib
from contextlib import suppress
from pathlib import Path

from .media import _binary


def configuration():
    directory = Path(os.getenv("CODEX_HOME", Path.home() / ".codex"))
    path = Path(os.getenv("VERITY_CODEX_CONFIG", directory / "config.toml"))
    try:
        server = tomllib.loads(path.read_text(encoding="utf-8-sig"))["mcp_servers"]["xichu_colab"]
        if server.get("enabled", True) and Path(server["command"]).is_file():
            return {k: server[k] for k in ("command", "args", "env") if k in server}
    except (OSError, KeyError, ValueError):
        pass
    # Fallback: check Antigravity xichu-colab plugin MCP manifest when no custom config path is forced.
    if not os.getenv("VERITY_CODEX_CONFIG"):
        plugin_mcp = Path.home() / ".gemini" / "config" / "plugins" / "xichu-colab" / ".mcp.json"
        try:
            data = json.loads(plugin_mcp.read_text(encoding="utf-8-sig"))
            servers = data.get("mcpServers", data)
            server = next(iter(servers.values())) if isinstance(servers, dict) and servers else None
            if isinstance(server, dict) and server.get("command") and Path(server["command"]).is_file():
                return {k: server[k] for k in ("command", "args", "env") if k in server}
        except (OSError, KeyError, ValueError, StopIteration):
            pass
    return None


async def dashboard(client):
    result = await invoke(client, "open_colab_dashboard", refresh=True)
    usage = result["usage"]
    return usage["balance_cu"], usage["active_count"]


async def invoke(client, tool, **arguments):
    reply = await asyncio.wait_for(client.call_tool(tool, arguments), timeout=2000 if tool == "colab_exec" else 240)
    obj = getattr(reply, "structured_content", None) or {}
    text = " ".join(getattr(block, "text", "") for block in reply.content)
    if reply.is_error or obj.get("error") or text.startswith(("错误", "[ERROR]")) or obj.get("success") is False:
        raise RuntimeError(tool)
    if not obj and text.startswith("{"):
        obj = json.loads(text)
    return obj


async def run_cloud(directory, note, canceled, *, speech=True, vision=False):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    cfg = configuration()
    if not cfg:
        raise RuntimeError("XichuColab is not configured")
    paths = []
    if speech:
        paths.append(("audio.flac", "colab_asr.py", "transcript.json"))
    if vision:
        paths.append(("vision.mp4", "colab_landmarks.py", "landmarks.json"))
    if not paths:
        raise ValueError("No cloud inputs selected")
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    # Give each stage a clean module namespace, including __future__ imports.
    commands = []
    for _, program, _ in paths:
        script = (scripts / program).read_text(encoding="utf8")
        commands.append(f"exec(compile({script!r}, {program!r}, 'exec'), {{'__name__': '__main__'}})")
    code = "\n".join(commands)
    for _, _, filename in paths:
        (directory / filename).unlink(missing_ok=True)
    name = "vl" + secrets.token_hex(6)
    opts = {"session_name": name}
    with open(os.devnull, "w") as errors:
        async with stdio_client(StdioServerParameters(**cfg), errlog=errors) as streams:
            async with ClientSession(*streams) as client:
                await client.initialize()
                before, count = await dashboard(client)
                if count or before < 1:
                    note("Colab busy or balance below 1 CU. No new runtime.")
                    raise RuntimeError("Colab unavailable")
                if canceled():
                    return
                try:
                    note(f"T4 · {name} · {before:.2f} CU")
                    await invoke(client, "colab_create_runtime", name=name, machine="T4", high_mem=False, probe=True)
                    if canceled():
                        return
                    for filename, _, _ in paths:
                        if canceled():
                            return
                        await invoke(client, "colab_upload", **opts, local_path=str(directory / filename),
                                     remote_path="/content/" + filename)
                    if canceled():
                        return
                    task = asyncio.create_task(invoke(client, "colab_exec", **opts, code=code,
                                                     auto_create=False, timeout=1800))
                    while not task.done():
                        await asyncio.wait([task], timeout=2)
                        if not task.done() and canceled():
                            task.cancel()
                            await asyncio.gather(task, return_exceptions=True)
                            return
                    await task
                    for _, _, filename in paths:
                        if canceled():
                            return
                        await invoke(client, "colab_download", **opts, remote_path="/content/" + filename,
                                     local_path=str(directory / filename))
                finally:
                    # Failure to write status (e.g. a full disk) cannot bypass release.
                    with suppress(Exception):
                        note(f"{name} · 正在停机核账 / Releasing runtime")
                    for attempt in range(3):
                        try:
                            await invoke(client, "colab_stop_runtime", **opts, reason="VerityLens finalizer")
                        except Exception:
                            pass
                        try:
                            after, active = await dashboard(client)
                            if active == 0:
                                note(f"T4 · {before-after:.2f} CU · {after:.2f} CU remaining · 0 active")
                                break
                        except Exception:
                            pass
                        await asyncio.sleep(2 + attempt * 3)
                    else:
                        note(f"{name} · STOP UNCONFIRMED · 请检查 Colab")
                        raise RuntimeError("Colab stop unconfirmed")


def transcribe(directory, note, canceled, *, speech=True, vision_rate=None):
    audio = directory / "audio.flac"
    video = directory / "vision.mp4"
    command = [_binary("ffmpeg"), "-nostdin", "-loglevel", "error", "-y", "-threads", "3",
               "-i", str(directory / "preview.mp4"), "-map_metadata", "-1", "-sn", "-dn"]
    try:
        if speech:
            subprocess.run(command + ["-map", "0:a:0", "-vn", "-ar", "16000", "-ac", "1", str(audio)],
                           check=True, capture_output=True, timeout=600)
        if vision_rate:
            vf = (f"fps={vision_rate:.8f}:start_time=0:round=up:eof_action=pass,"
                  "scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2")
            subprocess.run(command + ["-map", "0:v:0", "-an", "-vf", vf, "-frames:v", "1200", "-c:v",
                                      "libx264", "-pix_fmt", "yuv420p", "-crf", "21", "-threads", "3", str(video)],
                           check=True, capture_output=True, timeout=900)
        if sum(p.stat().st_size for p in (audio, video) if p.exists()) > 200 * 1024 ** 2:
            raise ValueError("Split cloud input exceeding 200 MiB.")
        asyncio.run(run_cloud(directory, note, canceled, speech=speech, vision=bool(vision_rate)))
    except ValueError:
        raise
    except Exception:
        raise ValueError("Colab processing failed. Check runtime status and billing. "
                         "Local preview retained. Import subtitles or create a new authorized job.") from None
    finally:
        audio.unlink(missing_ok=True)
        video.unlink(missing_ok=True)
