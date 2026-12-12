"""Regression tests for timed evidence, consent and bilingual comparison."""
import json
import os

import httpx
import pytest

from backend import semantic_sources
from backend.semantics import analyze, compare, parse_subtitles


def _cues(*lines):
    return [dict(start=i * 3, end=i * 3 + 2, text=t) for i, t in enumerate(lines)]


EN = (
    "Paris is the capital of France.", "The team has twelve members.", "The team has 20 members.",
    "Our project won an award.", "I think the design is beautiful.", "It might rain tomorrow.",
    "Lyon is the capital of France.",
)
ZH = (
    "法国的首都是巴黎。", "团队有十二名成员。", "团队有二十名成员。", "我们的项目获得了一个奖项。",
    "我觉得这个设计很漂亮。", "明天可能会下雨。", "法国的首都是里昂。",
)


def test_timed_text_and_voice(tmp_path):
    srt = tmp_path / "dialogue.srt"
    srt.write_text("1\n01:01:01,050 --> 01:01:02,010\n<i>Speaker 2: Hello &amp;\nwelcome!</i>\n"
                   "\n2\n01:01:03,100 --> 01:01:04,000\n说话人甲：你好\n", encoding="utf-8-sig")
    rows = parse_subtitles(srt)
    assert rows[0] == dict(start=3661.05, end=3662.01, speaker="Speaker 2", speaker_source="subtitle",
                           text="Hello & welcome!")
    assert rows[1]["speaker"] == "说话人甲" and rows[1]["text"] == "你好"
    vtt = tmp_path / "dialogue.vtt"
    vtt.write_text("WEBVTT\n\nNOTE ignored\n00:00.000 --> 00:01.000\n\nscene 01\n"
                   "00:01.125 --> 00:03.125 align:start\n<v Alex>Video <b>one</b>.</v>", encoding="utf-16")
    rows = parse_subtitles(vtt)
    assert rows == [dict(start=1.125, end=3.125, text="Video one.", speaker="Alex", speaker_source="subtitle")]


@pytest.mark.parametrize("data", [
    "", "speech without timestamps", "00:99:01 --> 00:99:02\ninvalid",
    "00:01.123 --> 00:01.100\nnegative length",
    '[{"start":0,"end":Infinity,"text":"A"}]',
    '[{"start":0,"end":false,"text":"A"}]',
    '{"segments":[{"start":0,"end":2,"text":33}]}',
    '[{"start":0,"end":3,"text":"\\ud800"}]',
])
def test_invalid_subtitles_are_rejected(tmp_path, data):
    source = tmp_path / "bad.vtt"
    source.write_text(data, encoding="utf-8")
    with pytest.raises(ValueError):
        parse_subtitles(source)


def test_json_word_alignment_and_untrusted_timestamps(tmp_path):
    raw = dict(start=0, end=9, text="First. Second.", language="en", words=[
        dict(start=0.5, end=1.2, word="First."), dict(start=2.7, end=3.3, word=" Second."),
    ])
    path = tmp_path / "asr.json"
    path.write_text(json.dumps({"segments": [raw]}), encoding="utf-8")
    report = analyze(parse_subtitles(path), 10)
    assert [(c["start"], c["end"]) for c in report["claims"]] == [(0.5, 1.2), (2.7, 3.3)]
    assert report["coverage"] == 0.13
    raw["words"][1]["word"] = " something else"
    other = analyze([raw], 10)
    assert [c["start"] for c in other["claims"]] == [0, 0]
    assert "words" not in other["cues"][0]


def _timed_asr(previous_end=2, first_token_end=2.8):
    return [
        dict(start=0, end=previous_end, text="Introduction."),
        dict(start=2, end=5, language="en", text="The project started.",
             words=[dict(start=2, end=first_token_end, text="The"),
                    dict(start=3.4, end=4, text=" project"), dict(start=4, end=5, text=" started.")]),
    ]


@pytest.mark.parametrize("onset,method", [(1.8, "pause_end"), (2.2, "contiguous_pause_end")])
def test_asr_display_trim_preserves_source(onset, method):
    cues = _timed_asr()
    baseline = analyze(cues, 7)
    report = analyze(cues, 7, pauses=[{"start": onset, "end": 3.4}])
    new = report["cues"][1]
    assert new["start"] == 3.32 == report["claims"][1]["start"]
    assert new["original_start"] == baseline["cues"][1]["start"] == cues[1]["start"] == 2
    assert new["timing_source"] == method and new["words"] == cues[1]["words"]
    assert report["language_quality"]["refined_start_count"] == 1
    assert report["checks"][0]["start"] == 3.32


@pytest.mark.parametrize("previous,first_end,quiet_start,quiet_end", [
    (1.8, 2.8, 2.2, 3.4),  # no touching previous boundary
    (2, 2.5, 2.2, 3.4),  # short first token
    (2, 2.8, 2.35, 3.4),  # silence too far from prior end
    (2, 3.5, 2.2, 3.4),  # token extends beyond silence
    (2, 2.8, 1.7, 4.1),  # shift would exceed the limit
    (2, 2.8, 1.7, 5.1),  # no sound within this cue
    (2, 2.8, 1.9, 2.25),  # brief quiet interval
])
def test_no_display_trim_without_evidence(previous, first_end, quiet_start, quiet_end):
    cues = _timed_asr(previous, first_end)
    report = analyze(cues, 7, pauses=[{"start": quiet_start, "end": quiet_end}])
    assert report["cues"][1]["start"] == 2
    assert report["language_quality"]["refined_start_count"] == 0


def test_no_trim_for_manual_cues_or_cues_missing_language():
    pauses = [{"start": 1.8, "end": 3.4}]
    cues = _timed_asr()
    cues[1].pop("language")
    assert analyze(cues, 7, pauses=pauses)["cues"][1]["start"] == 2
    cues[1].pop("words")
    assert analyze(cues, 7, pauses=pauses)["cues"][1]["start"] == 2
    assert analyze(cues, 7, pauses=pauses, automatic_asr=True)["cues"][1]["start"] == 3.32


def test_speech_rates_overlap_clip_repetition_and_empty():
    rows = [
        dict(start=1, end=4, text="I see, I see!"),
        dict(start=2, end=5, text="中国，中国。"),
        dict(start=5, end=10, text="中国，中国。"),
        dict(start=8, end=11, text="outside"),
    ]
    report = analyze(rows, 8)
    assert report["coverage"] == 0.875
    assert report["language_quality"]["discarded_count"] == 1
    assert report["language_quality"]["clipped_count"] == 1
    assert rows[2]["end"] == 10
    assert report["cues"][0]["rate"] == 80
    assert report["cues"][1]["unit"] == "char/min"
    assert [(r["text"], r["count"]) for r in report["repetitions"] if r["type"] == "phrase"] == [
        ("I see", 2), ("中国", 2), ("中国", 2),
    ]
    assert report["repetitions"][-1]["first_start"] == 2
    assert analyze([], 120)["coverage"] == 0
    assert analyze([], 120)["language_quality"]["evidence_coverage"] is None


@pytest.mark.parametrize("lines", [ZH, EN])
def test_private_bilingual_pipeline(lines, monkeypatch):
    monkeypatch.setattr(semantic_sources, "_fetch", lambda *a: pytest.fail("Network without consent"))
    events = []
    data = analyze(_cues(*lines), 21, progress=lambda pc, step: events.append((pc, step)))
    assert [x["kind"] for x in data["claims"]] == ["fact"] * 4 + ["opinion", "speculation", "fact"]
    assert [(x["first"]["start"], x["second"]["start"]) for x in data["conflicts"]] == [(3, 6), (0, 18)]
    assert data["conflicts"][0]["reason_en"].startswith("Quantity")
    assert all(x["status"] == "insufficient" and x["sources"] == [] for x in data["checks"])
    assert len(data["checks"]) == 5 and data["language_quality"]["evidence_coverage"] == 0
    assert events[0] == (0, "language") and events[-1] == (100, "verify")
    assert [p for p, _ in events] == sorted(p for p, _ in events)


@pytest.mark.parametrize("first,second,kind", [
    ("I signed the contract.", "I didn't sign the contract.", "polarity"),
    ("我签了合同。", "我没有签过合同。", "polarity"),
    ("The meeting was held in Rome.", "The meeting was held in Osaka.", "location"),
    ("会议在上海举行。", "会议在北京举行。", "location"),
    ("The project began in 2021.", "The project began in 2023.", "time"),
    ("The meeting starts at 3 pm.", "The meeting starts at 17:00.", "time"),
    ("会议于2025年3月2日举行。", "会议于2025年4月2日举行。", "time"),
    ("The meeting was held on May 3, 2024.", "The meeting was held on May 4, 2024.", "time"),
    ("2025年我们售出100件。", "2025年我们售出200件。", "number"),
    ("The team has 12 members.", "團隊有二十名成員。", "number"),
    ("巴黎是法國的首都。", "Paris is not the capital of France.", "capital"),
    ("2020年法国人口为67601110人。", "The population of France was 12000000 in 2020.", "population"),
])
def test_comparison_slots(first, second, kind):
    pair = analyze(_cues(first, second), 8)["conflicts"]
    assert len(pair) == 1
    assert pair[0]["relation"] == kind
    assert pair[0]["first"]["text"] == first
    assert pair[0]["second"]["text"] == second


@pytest.mark.parametrize("first,second", [
    ("In 2020 we sold 30 items.", "In 2021 we sold 40 items."),
    ("The team has at least 12 members.", "The team has 20 members."),
    ("The team has 12 members.", "The team has twelve members."),
    ("Paris is the capital of France.", "Lyon is not the capital of France."),
    ("Paris is not the capital of France.", "Lyon is not the capital of France."),
    ("2020年法国人口为67601110人。", "2021年法国人口为67301000人。"),
    ("The meeting starts at 3 pm.", "The meeting starts at 15:00."),
    ("我觉得这里有12个人。", "这里有20个人。"),
    ("会议可能在上海举行。", "会议在北京举行。"),
])
def test_no_false_conflict(first, second):
    assert not analyze(_cues(first, second), 8)["conflicts"]


def test_cross_video_only_and_speaker_scope():
    a = dict(id="1", name="book", **analyze(_cues(EN[1], EN[0]), 9))
    b = dict(id="2", name="audio", **analyze(_cues(ZH[2], ZH[6]), 9))
    pairs = compare([a, a, b])
    assert len(pairs) == 2
    assert {(p["first"]["video_id"], p["second"]["video_id"]) for p in pairs} == {("1", "2")}
    assert "video_id" not in a["claims"][0]
    rows = _cues("I signed the contract.", "I did not sign the contract.")
    rows[0]["speaker"], rows[1]["speaker"] = "Alex", "Taylor"
    assert not analyze(rows, 6)["conflicts"]
    for cue in rows:
        cue["speaker_source"] = "acoustic_cluster"
    assert analyze(rows, 6)["conflicts"]


def test_source_failure_keeps_evidence_empty_and_reuses_cache(monkeypatch):
    calls = []

    def timeout(url, seconds):
        calls.append(url)
        raise httpx.ReadTimeout("test network outage")

    monkeypatch.setattr(semantic_sources, "_fetch", timeout)
    checks = analyze(_cues(*EN), 24, True)["checks"]
    assert len(calls) == 2  # two attempts, then failure cached for all matching claims
    assert all(url.startswith("https://api.worldbank.org/v2/country?") for url in calls)
    assert all(check["status"] == "insufficient" and not check["sources"] for check in checks)
    assert checks[0]["reason_code"] == "unavailable"
    assert checks[3]["reason_code"] == "unsupported"


def test_online_budget_and_privacy(monkeypatch):
    urls = []

    def record(url, seconds):
        urls.append(url)
        return [{"name": "unrelated"}], {"url": url}

    monkeypatch.setattr(semantic_sources, "_fetch", record)
    rows = _cues(*(f"The population of PrivateName was 321 in {year}." for year in range(2000, 2010)))
    checks = analyze(rows, 30, True)["checks"]
    assert len(urls) <= 16
    assert not any("PrivateName" in url or "321" in url for url in urls)
    assert checks[-1]["reason_code"] == "budget"
    assert all(check["status"] == "insufficient" for check in checks)


@pytest.mark.skipif(os.getenv("VERITYLENS_LIVE") != "1", reason="Requires opt-in HTTPS access to the World Bank")
def test_live_world_bank_bilingual():
    report = analyze(_cues(*EN, *ZH), 45, True)
    checks = report["checks"]
    assert [c["status"] for c in checks] == ["supported"] + ["insufficient"] * 3 + ["contradicted"] + [
        "supported", "insufficient", "insufficient", "insufficient", "contradicted",
    ]
    for index in (0, 4, 5, 9):
        source = checks[index]["sources"][0]
        assert source["url"].startswith("https://api.worldbank.org/v2/")
        assert len(source["sha256"]) == 64
        assert json.loads(source["excerpt"])["capitalCity"] == "Paris"
