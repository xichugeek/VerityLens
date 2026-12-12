import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from backend import cloud, exports, models, semantics

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cues():
    return semantics.parse_subtitles(ROOT / "demo/zh.srt")


def test_price_confirmation_expires_and_binds_to_input(monkeypatch, cues):
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-placeholder")
    q = models.quote("astra", cues)
    assert 0 < q["usd_max"] < .2 and q["host"] == "api.openai.com"
    with pytest.raises(ValueError):
        models.consume(q["token"], "astra", cues[:-1])
    q = models.quote("astra", cues)
    models.consume(q["token"], "astra", cues)
    with pytest.raises(ValueError):
        models.consume(q["token"], "astra", cues)
    monkeypatch.setattr(models.time, "monotonic", lambda: 0)
    q = models.quote("astra", cues)
    monkeypatch.setattr(models.time, "monotonic", lambda: 1801)
    with pytest.raises(ValueError):
        models.consume(q["token"], "astra", cues)


@pytest.mark.parametrize("mode", ["astra", "custom"])
def test_text_only_request_and_link_validation(monkeypatch, cues, mode):
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-placeholder")
    monkeypatch.setenv("VERITY_MODEL_URL", "https://provider.invalid/v1/chat/completions")
    monkeypatch.setenv("VERITY_MODEL_ID", "unit-test")
    monkeypatch.setenv("VERITY_MODEL_KEY", "unit-test-placeholder")
    monkeypatch.setenv("VERITY_INPUT_USD_M", "8")
    monkeypatch.setenv("VERITY_OUTPUT_USD_M", "40")
    q = models.quote(mode, cues)

    def fake_post(url, **kwargs):
        assert url.startswith("https://")
        request = kwargs["json"]
        assert "unit-test-placeholder" not in json.dumps(request)
        assert "audio" not in request and "files" not in request and "video" not in request
        raw = json.dumps({"observations": [{"cue": 2, "text": "Review quote"}, {"cue": 100, "text": "Invalid"}]})
        if mode == "astra":
            assert request["model"] == "gpt-6.3-astra" and request["store"] is False
            response = {"output": [{"type": "reasoning"}, {"content": [{"type": "output_text", "text": raw}]}]}
        else:
            response = {"choices": [{"message": {"content": raw}}]}
        return httpx.Response(200, json=response, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    result = models.enhance(mode, cues, models.consume(q["token"], mode, cues))
    assert result["observations"] == [dict(start=cues[2]["start"], text="Review quote", quote=cues[2]["text"])]


def test_quota_error_does_not_disclose_provider_content(monkeypatch, cues):
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-placeholder")

    def denied(url, **kwargs):
        return httpx.Response(429, request=httpx.Request("POST", url),
                              json={"error": {"code": "credit_balance_exhausted", "message": "sensitive"}})

    monkeypatch.setattr(httpx, "post", denied)
    with pytest.raises(ValueError, match="Insufficient provider credits") as err:
        models.enhance("astra", cues, models.fingerprint("astra", cues))
    assert "sensitive" not in str(err.value)


def test_cloud_shutdown_on_error(tmp_path, monkeypatch):
    from contextlib import asynccontextmanager
    import mcp
    import mcp.client.stdio
    calls = []

    class Session:
        async def initialize(self):
            pass

        async def call_tool(self, tool, args):
            calls.append(tool)
            if tool == "colab_upload":
                assert args["remote_path"].startswith("/content/")
                assert args["local_path"].endswith("audio.flac")
                raise ConnectionError()
            return SimpleNamespace(content=[], structured_content={"usage": {"balance_cu": 2, "active_count": 0}},
                                   is_error=False)

    @asynccontextmanager
    async def transport(*args, **kwargs):
        yield ()

    @asynccontextmanager
    async def session():
        yield Session()

    monkeypatch.setattr(mcp.client.stdio, "stdio_client", transport)
    monkeypatch.setattr(mcp, "ClientSession", session)
    monkeypatch.setattr(cloud, "configuration", lambda: dict(command="unit-test"))
    notes = []
    with pytest.raises(ConnectionError):
        asyncio.run(cloud.run_cloud(tmp_path, notes.append, lambda: False))
    assert calls == ["open_colab_dashboard", "colab_create_runtime", "colab_upload",
                     "colab_stop_runtime", "open_colab_dashboard"]
    assert "0 active" in notes[-1]


def test_html_escapes_and_no_result_without_cues(cues):
    analysis = semantics.analyze(cues, 30)
    analysis["claims"][0]["text"] = "<img src=x onerror=alert(1)>"
    data = dict(**analysis, media={"width": 8, "height": 8, "fps": 1, "duration": 30, "pauses": [],
                "quality": dict(visual_fps=1, brightness=2, sharpness=3, face_coverage_pct=0, blink_candidates=None)},
                name="<script>danger()</script>", created_at="", project="&", online=False, sha256="abc")
    html = exports.document(data)
    assert "<script>" not in html and "<img" not in html
    assert "&lt;script&gt;" in html
    assert "No usable transcript" in exports.document({**data, **semantics.analyze([], 30)}, True)


def test_visual_consent_only_produces_silent_downsample(tmp_path, monkeypatch):
    import shutil
    from backend.media import probe
    shutil.copy(ROOT / "demo/zh.mp4", tmp_path / "preview.mp4")
    checked = []

    async def inspect(directory, note, canceled, *, speech, vision):
        assert not speech and vision and not (directory / "audio.flac").exists()
        d = probe(directory / "vision.mp4")
        assert not d["has_audio"] and max(d["width"], d["height"]) <= 640
        assert d["fps"] <= 10
        checked.append(True)

    monkeypatch.setattr(cloud, "run_cloud", inspect)
    cloud.transcribe(tmp_path, lambda _: None, lambda: False, speech=False, vision_rate=5.)
    assert checked and not (tmp_path / "vision.mp4").exists()


def test_face_overlay_tracks_expire_and_invalid_coordinates_rejected():
    from backend.landmarks import attach
    media = dict(events=[])
    frames = [dict(time=i/5, faces=[dict(box=[.4, .3, .25, .3], points=[[.5, .5]], roll_deg=angle)],
                   poses=[]) for i, angle in enumerate([0, 12])]
    attach(media, frames, 5)
    assert frames[0]["faces"][0]["id"] == frames[1]["faces"][0]["id"]
    assert media["events"][0]["type"] == "head_motion"
    frames[0]["faces"][0]["points"][0][1] = float("nan")
    with pytest.raises(ValueError):
        attach(media, frames, 5)
