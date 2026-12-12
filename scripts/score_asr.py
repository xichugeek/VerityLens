"""Score existing Colab transcripts against synthetic test clips without ASR inference."""
import argparse
import hashlib
import json
import statistics
import sys
import tempfile
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import media
from backend.semantic_rules import numbers
from backend.semantics import analyze, parse_subtitles


def tokens(language, text, numeric=True):
    if numeric:
        text = numbers(text)
    text = "".join(" " if unicodedata.category(c).startswith("P") else c for c in text)
    if language == "en":
        return text.split()
    return [char for char in text if not char.isspace()]


def error_rate(reference, hypothesis):
    """Levenshtein distance using unit insertion, deletion and substitution costs."""
    previous = list(range(len(hypothesis) + 1))
    for i, ref in enumerate(reference, 1):
        current = [i]
        for j, hyp in enumerate(hypothesis, 1):
            current.append(min(previous[j] + 1, current[-1] + 1, previous[j - 1] + (ref != hyp)))
        previous = current
    edits = previous[-1]
    return dict(reference_units=len(reference), observed_units=len(hypothesis), edits=edits,
                error_rate=round(edits / len(reference), 6) if reference else None)


def offsets(reference, detected, language):
    def keys(rows):
        return [tuple(tokens(language, row["text"])) for row in rows]

    # No fabricated times for punctuation differences, unmatched or missing lines.
    matches = SequenceMatcher(None, keys(reference), keys(detected), autojunk=False)
    entries = []
    for a, b, size in matches.get_matching_blocks():
        for i in range(size):
            ref, actual = reference[a + i], detected[b + i]
            entries.append(dict(line=a + i + 1, reference_start_s=ref["start"], observed_start_s=actual["start"],
                                delta_ms=round((actual["start"] - ref["start"]) * 1000)))
    errors = [abs(entry["delta_ms"]) for entry in entries]
    return dict(reference_count=len(reference), observed_count=len(detected), matched=len(entries),
                mean_abs_ms=round(statistics.mean(errors), 2) if errors else None,
                max_abs_ms=max(errors, default=None), within_500ms=sum(e <= 500 for e in errors),
                offsets=entries)


def score(folder, videos, lang, online):
    video = videos / f"{lang}.mp4"
    gold = folder / f"{lang}.json"
    if not gold.is_file():
        gold = folder / f"{lang}.srt"
    prediction = folder / f"{lang}.asr.json"
    with tempfile.TemporaryDirectory(prefix="veritylens-asr-") as tmp:
        info = media.analyze(video, Path(tmp), lambda *_: None)
    duration = info["duration"]
    reference, transcript = parse_subtitles(gold), parse_subtitles(prediction)
    baseline = analyze(transcript, duration)
    grouped = media.assign_speakers(transcript, info)
    report = analyze(grouped, duration, online=online, pauses=info["pauses"])

    def score_text(numeric):
        rows = [" ".join(item["text"] for item in group) for group in (reference, transcript)]
        return error_rate(*(tokens(lang, row, numeric) for row in rows))

    return dict(
        sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (video, gold, prediction)},
        duration_s=duration, asr_segments=len(transcript), metric="WER" if lang == "en" else "CER",
        punctuation_only=score_text(False), normalized=score_text(True),
        raw_cue_starts=offsets(reference, baseline["cues"], lang),
        raw_claim_starts=offsets(reference, baseline["claims"], lang),
        refined_start_count=report["language_quality"]["refined_start_count"],
        refinement_methods=Counter(c["timing_source"] for c in report["cues"] if "timing_source" in c),
        pause_threshold_db=info["quality"]["pause_threshold_db"],
        pauses=info["pauses"],
        cue_starts=offsets(reference, report["cues"], lang),
        claim_starts=offsets(reference, report["claims"], lang),
        claim_types=Counter(c["kind"] for c in report["claims"]), coverage=report["coverage"],
        conflict_pairs=[dict(first=pair["first"]["text"], first_s=pair["first"]["start"],
                             second=pair["second"]["text"], second_s=pair["second"]["start"],
                             relation=pair["relation"]) for pair in report["conflicts"]],
        check_statuses=Counter(c["status"] for c in report["checks"]), checks=report["checks"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--videos", type=Path, default=ROOT / "demo")
    parser.add_argument("--fixtures", type=Path, default=ROOT / "demo")
    parser.add_argument("--output", type=Path, default=ROOT / "docs/asr-results.json")
    parser.add_argument("--online", action="store_true", help="Allow World Bank public dataset requests")
    args = parser.parse_args()
    report = {
        "scope": "Two synthetic recordings only. Timing heuristics were tuned and tested on these same files. "
                 "This is a regression check, not an independent estimate of recognition or sync accuracy.",
        "method": "Levenshtein edits / reference units. Preserve case. Ignore punctuation and spaces between "
                  "Chinese characters. Normalized scores additionally map written numbers to digits.",
        "timing": "Ordered exact normalized statement matches. Offset = analysis start minus scheduled synthetic "
                  "audio clip start, in milliseconds. Clip starts may include silence. Raw times derive from "
                  "ASR words. Display times can trim leading quiet intervals, retaining 80 ms before sound.",
        "online": args.online,
    }
    for lang in ("en", "zh"):
        result = report[lang] = score(args.fixtures, args.videos, lang, args.online)
        print(lang, result["metric"], result["normalized"], result["check_statuses"],
              "mean absolute start error (ms)", result["cue_starts"]["mean_abs_ms"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
