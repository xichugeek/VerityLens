"""Tests for multimodal fusion, Wikipedia open verification, Gemini mode, reanalysis, and URL guards."""
from __future__ import annotations

import json
import httpx
import pytest
from fastapi.testclient import TestClient

from backend import exports, models, multimodal, semantic_rules, semantic_sources, semantics
from backend.main import _safe_public_url, app


def test_signals_detects_predictions_superlatives_metrics_and_entities():
    sig = semantic_rules.signals(
        "By 2028, Tesla will build 100 gigawatts of solar capacity and produce 10 million Optimus robots."
    )
    assert sig["is_prediction"] is True
    assert "100 gigawatts" in sig["metrics"]
    assert "10 million" in sig["metrics"]
    assert "Tesla, Inc." in sig["entities"]
    assert "Optimus (robot)" in sig["entities"]

    sup = semantic_rules.signals("FSD v15 is 10x safer and the most advanced system ever built.")
    assert sup["is_superlative"] is True
    assert "Tesla Autopilot" in sup["entities"]


def test_open_verify_wikipedia_corroboration_contradiction_and_prediction(monkeypatch):
    def fake_wiki(entity, lang, timeout):
        if entity == "Tesla, Inc.":
            extract = (
                "Tesla, Inc. is an American multinational automotive and clean energy company. "
                "Tesla was incorporated in July 2003 by Martin Eberhard and Marc Tarpenning. "
                "Its headquarters are located in Austin, Texas."
            )
            return (
                {"title": "Tesla, Inc.", "extract": extract, "sentences": extract.split(". ")},
                {
                    "url": "https://en.wikipedia.org/wiki/Tesla,_Inc.",
                    "title": "Wikipedia • Tesla, Inc.",
                    "retrieved_at": "2026-12-18T12:00:00+00:00",
                    "sha256": "a" * 64,
                    "terms_url": "https://creativecommons.org/licenses/by-sa/4.0/",
                },
            )
        return None

    monkeypatch.setattr(semantic_sources, "_fetch_wikipedia", fake_wiki)
    cues = [
        dict(start=0.0, end=3.0, text="Tesla was founded in 2003 as an automotive company."),
        dict(start=3.5, end=6.5, text="Tesla was founded in 2015 in California."),
        dict(start=7.0, end=10.0, text="By 2028, Tesla will deploy 1 million Robotaxis."),
        dict(start=10.5, end=13.5, text="Tesla is expanding gigafactories across multiple continents."),
    ]
    report = semantics.analyze(cues, 15.0, online=False, open_verify=True)
    checks = report["checks"]
    assert len(checks) == 4
    assert checks[0]["status"] == "supported" and checks[0]["reason_code"] == "wiki_supported"
    assert checks[1]["status"] == "contradicted" and checks[1]["reason_code"] == "wiki_contradicted"
    assert checks[2]["status"] == "insufficient" and checks[2]["reason_code"] == "prediction_context"
    assert checks[2]["sources"][0]["title"] == "Wikipedia • Tesla, Inc."
    assert checks[3]["status"] == "insufficient" and checks[3]["reason_code"] == "context_found"
    assert report["language_quality"]["prediction_count"] == 1
    assert report["language_quality"]["context_attached_count"] == 4


def test_multimodal_fusion_aligns_audio_vision_and_claims():
    cues = [
        dict(start=0.0, end=3.0, text="Welcome everyone to Austin."),
        dict(start=4.0, end=8.0, text="Tesla is building a 100 gigawatt solar network by 2028."),
        dict(start=9.0, end=12.0, text="The team has 12 members."),
        dict(start=13.0, end=16.0, text="The team has 20 members."),
    ]
    analysis = semantics.analyze(cues, 20.0, online=False)
    media = {
        "duration": 20.0,
        "width": 1280,
        "height": 720,
        "fps": 24.0,
        "has_audio": True,
        "quality": {
            "visual_fps": 6.0, "brightness": 120.0, "sharpness": 90.0,
            "face_coverage_pct": 85.0, "blink_candidates": 2, "rms_db": -20.0, "pitch_median_hz": 120.0,
        },
        "audio": [
            {"time": 0.5, "end": 1.0, "db": -22.0, "pitch": 120.0},
            {"time": 1.5, "end": 2.0, "db": -22.0, "pitch": 120.0},
            {"time": 4.5, "end": 5.5, "db": -16.0, "pitch": 150.0},
            {"time": 9.5, "end": 10.5, "db": -21.0, "pitch": 122.0},
            {"time": 13.5, "end": 14.5, "db": -15.5, "pitch": 148.0},
        ],
        "pauses": [{"start": 3.0, "end": 3.9}],
        "frames": [],
        "landmarks": [
            {"time": 0.5, "faces": [{"id": 1, "box": [0.3, 0.2, 0.3, 0.4], "points": [[0.5, 0.5]],
                                     "yaw_deg": 0.0, "pitch_deg": 0.0, "roll_deg": 0.0,
                                     "eye_ratio": 0.28, "mouth_ratio": 0.12}], "poses": []},
            {"time": 1.5, "faces": [{"id": 1, "box": [0.3, 0.2, 0.3, 0.4], "points": [[0.5, 0.5]],
                                     "yaw_deg": 0.0, "pitch_deg": 0.0, "roll_deg": 0.0,
                                     "eye_ratio": 0.28, "mouth_ratio": 0.12}], "poses": []},
            {"time": 2.5, "faces": [{"id": 1, "box": [0.3, 0.2, 0.3, 0.4], "points": [[0.5, 0.5]],
                                     "yaw_deg": 0.0, "pitch_deg": 0.0, "roll_deg": 0.0,
                                     "eye_ratio": 0.28, "mouth_ratio": 0.12}], "poses": []},
            {"time": 5.0, "faces": [{"id": 1, "box": [0.3, 0.2, 0.3, 0.4], "points": [[0.5, 0.5]],
                                     "yaw_deg": 18.5, "pitch_deg": 2.0, "roll_deg": 1.0,
                                     "eye_ratio": 0.25, "mouth_ratio": 0.22}], "poses": []},
        ],
        "events": [{"time": 5.0, "type": "head_motion", "text": "头部偏转", "text_en": "Head yaw change"}],
    }
    fused = multimodal.fuse(media, analysis)
    summary = fused["truth_summary"]
    highlights = fused["multimodal_highlights"]
    assert summary["claim_breakdown"]["prediction"] == 1
    assert summary["consistency"]["conflicts"] == 1
    assert summary["multimodal"]["landmark_mode"] == "mediapipe"
    assert len(highlights) >= 2
    solar = next(h for h in highlights if "100 gigawatt" in h["text"])
    assert solar["audio"]["db_delta"] >= 3.0
    assert solar["audio"]["pre_pause_s"] == pytest.approx(0.9, abs=0.05)
    assert solar["vision"]["yaw_delta"] == pytest.approx(18.5, abs=0.5)
    assert any(t["kind"] == "vision" for t in solar["tags"])
    assert any(t["kind"] == "audio" for t in solar["tags"])

    html = exports.document({
        **analysis, **fused, "media": media, "id": "0" * 32,
        "name": "Speech.mp4", "project": "Demo", "created_at": "2026-12-18",
        "online": False, "open_verify": False, "sha256": "b" * 64,
    })
    assert "多模态核查摘要" in html
    assert "跨模态聚焦复核时刻" in html


def test_gemini_mode_quote_and_enhance(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    cues = [dict(start=0.0, end=2.0, text="Starship reached orbit in 2026.")]
    q = models.quote("gemini", cues)
    assert q["host"] == "generativelanguage.googleapis.com" and q["usd_max"] > 0

    def fake_post(url, **kwargs):
        assert "generativelanguage.googleapis.com" in url
        assert kwargs["headers"]["x-goog-api-key"] == "test-gemini-key"
        raw = json.dumps({"observations": [{"cue": 0, "text": "Verify Starship orbital milestone date."}]})
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": raw}]}}], "usageMetadata": {"totalTokenCount": 42}},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    res = models.enhance("gemini", cues, models.consume(q["token"], "gemini", cues))
    assert res["observations"][0]["text"] == "Verify Starship orbital milestone date."


@pytest.mark.parametrize("bad_url", [
    "http://example.com/video.mp4",
    "https://localhost/video.mp4",
    "https://127.0.0.1/video.mp4",
    "https://192.168.1.5/video.mp4",
    "https://10.0.0.1/video.mp4",
    "file:///C:/Windows/win.ini",
])
def test_url_import_blocks_unsafe_urls(bad_url):
    with pytest.raises(ValueError):
        _safe_public_url(bad_url)


def test_url_import_accepts_public_https():
    assert _safe_public_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ").startswith("https://")
