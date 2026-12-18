"""Timed subtitle ingestion and deterministic, auditable language analysis."""
from __future__ import annotations

import html
import json
import math
import re
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

from .semantic_rules import canonical, classify, signals
from .semantic_sources import Verifier


_TIMESTAMP = r"(?:(?:\d{1,4}):)?[0-5]?\d:[0-5]?\d(?:[.,]\d{1,3})?"
_TIMING = re.compile(rf"^({_TIMESTAMP})\s*-->\s*({_TIMESTAMP})(?:\s.*)?$")
_MARKUP = re.compile(r"</?(?:v(?:\.[^ >]+)?(?: [^>]*)?|[ibu]|ruby|rt|c(?:\.[^ >]+)*|lang(?: [^>]*)?)>|<\d[\d.:]*>", re.I)
_SENTENCE = re.compile(
    r"(?<=[。！？；!?;])\s*|(?<!\b[A-Za-z]\.)(?<=\.)\s+"
    r"|(?<=[,，])\s*(?=but\b|however\b|但|然而|(?:our|the) \w+ (?:has|is)\b|[\u3400-\u9fff]{1,6}(?:有|是))",
    re.I,
)
_WORD = re.compile(r"[\u3400-\u9fff]|[^\W_\u3400-\u9fff]+(?:['’\-][^\W_\u3400-\u9fff]+)*", re.UNICODE)
_MAX_CUES = 100_000
_MAX_CLAIMS = 100_000
_MAX_CONFLICTS = 5000


def _seconds(raw: str) -> float:
    total = 0
    for part in raw.replace(",", ".").split(":"):
        total = total * 60 + float(part)
    return round(total, 3)


def _align_words(items, start: float, end: float, text: str) -> list[dict]:
    """Use optional word alignment only if the text and timings agree exactly."""
    if not isinstance(items, list) or not items or len(items) > 4096:
        return []
    words, pieces = [], []
    for word in items:
        if not isinstance(word, dict):
            return []
        piece = word.get("text", word.get("word"))
        if not isinstance(piece, str) or len(piece) > 4096:
            return []
        try:
            left, right = float(word["start"]), float(word["end"])
        except (KeyError, TypeError, OverflowError, ValueError):
            return []
        if not start - 0.001 <= left <= right <= end + 0.001 or (words and left < words[-1]["start"]):
            return []
        pieces.append(piece)
        words.append(dict(start=max(start, left), end=min(right, end), text=piece))
    if "".join("".join(pieces).split()) != "".join(text.split()):
        return []
    return words


def _split_aligned(cue: dict) -> list[dict]:
    """Split long ASR cues only on word boundaries with real timestamps."""
    words = cue.get("words")
    if not words or len(words) < 2:
        return [cue]
    compact = [i for i, char in enumerate(cue["text"]) if not char.isspace()]
    split_at = set()
    for match in _SENTENCE.finditer(cue["text"]):
        split_at.add(match.end())
    left = first = size = 0
    pieces = []
    for i, word in enumerate(words):
        size += len("".join(word["text"].split()))
        last = i == len(words) - 1
        right = compact[size] if size < len(compact) else len(cue["text"])
        if not last and right not in split_at and words[i + 1]["start"] - word["end"] < 1.0:
            continue
        start, end = words[first]["start"], word["end"]
        fragment = cue["text"][left:right].strip()
        if start >= end or not fragment:
            return [cue]
        pieces.append(dict(cue, start=start, end=end, text=fragment, words=words[first:i + 1]))
        left, first = right, i + 1
    return pieces


def _refine_starts(cues: list[dict], pauses: list[dict], duration: float, automatic_asr: bool) -> int:
    """Trim leading quiet time for ASR display only. No change to original word times."""
    gaps = sorted((p["start"], p["end"]) for p in pauses if p["end"] - p["start"] > 0.350001)
    starts = [left for left, _ in gaps]
    adjusted = 0
    for index, cue in enumerate(cues):
        if not automatic_asr and not (cue.get("words") and cue.get("language")):
            continue
        original = cue["start"]
        position = bisect_right(starts, original) - 1
        method = "pause_end"
        if position < 0 or gaps[position][1] <= original:
            # Some ASR engines assign a whole quiet gap to the first token
            # following a contiguous cue. Require all three indicators.
            if not index or not cue.get("words") or position + 1 >= len(gaps):
                continue
            position += 1
            left, onset = gaps[position]
            token = cue["words"][0]
            if (abs(cues[index - 1]["end"] - original) > 0.050001
                    or left - original > 0.250001
                    or token["end"] - token["start"] < 0.599999
                    or not left <= token["end"] < onset):
                continue
            method = "contiguous_pause_end"
        left, onset = gaps[position]
        if not original < onset < min(cue["end"], duration) or onset - original > 2.0:
            continue
        display_start = round(onset - 0.08, 3)
        next_start = cues[index + 1]["start"] if index + 1 < len(cues) else duration
        if original < display_start < next_start:
            cue.update(start=display_start, original_start=original,
                       timing_source=method, quiet_interval={"start": left, "end": onset})
            adjusted += 1
    return adjusted


def _validated(rows) -> list[dict]:
    if not isinstance(rows, list) or len(rows) > _MAX_CUES:
        raise ValueError(f"Expected at most {_MAX_CUES} timed cues")
    result = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not isinstance(row.get("text"), str):
            raise ValueError(f"Missing text in cue {index}")
        try:
            start, end = float(row["start"]), float(row["end"])
        except (KeyError, TypeError, OverflowError, ValueError) as error:
            raise ValueError(f"Missing or invalid timing in cue {index}") from error
        if (isinstance(row["start"], bool) or isinstance(row["end"], bool)
                or not 0 <= start < end or not math.isfinite(end)):
            raise ValueError(f"Invalid time interval in cue {index}")
        text = row["text"].strip()
        if not text:
            continue
        if len(text) > 4096:
            raise ValueError(f"Cue {index} exceeds 4096 characters")
        text.encode("utf-8")  # Reject unpaired JSON surrogates before persisting reports.
        cue = dict(start=start, end=end, text=text)
        if words := _align_words(row.get("words"), start, end, text):
            cue["words"] = words
        if isinstance(row.get("language"), str) and re.fullmatch(r"[a-zA-Z-]{2,15}", row["language"]):
            cue["language"] = row["language"]
        speaker = row.get("speaker")
        if speaker is not None and str(speaker).strip():
            if not isinstance(speaker, (str, int)) or len(str(speaker)) > 80:
                raise ValueError(f"Invalid speaker in cue {index}")
            cue["speaker"] = str(speaker).strip()
            cue["speaker"].encode("utf-8")
            cue["speaker_source"] = "acoustic_cluster" if row.get("speaker_source") == "acoustic_cluster" else "subtitle"
        result.append(cue)
    return sorted(result, key=lambda cue: cue["start"])


def _read_timed_text(text: str) -> list[dict]:
    rows = []
    current, lines = None, []

    def finish():
        if current is None:
            return
        raw = " ".join(lines).strip()
        voice = re.match(r"^<v(?:\.[^ >]+)? ([^>]{1,80})>", raw, re.I)
        if voice:
            current["speaker"] = html.unescape(voice[1])
        raw = html.unescape(_MARKUP.sub("", raw))
        # Only explicit speaker prefixes. Do not interpret e.g. "Budget: 10" as a label.
        if not voice and (label := re.match(r"^((?:speaker|说话人|发言人)\s*[\w-]{1,30}|[A-Z])[：:]\s*", raw, re.I)):
            current["speaker"] = label[1]
            raw = raw[label.end():]
        rows.append(dict(current, text=raw))

    ignore = False
    content = text.splitlines()
    for i, raw in enumerate(content):
        line = raw.strip()
        if not line:
            finish()
            current, lines, ignore = None, [], False
        elif ignore:
            continue
        elif current is None and re.match(r"^(NOTE|STYLE|REGION)(?:\s|$)", line):
            ignore = True
        elif matches := _TIMING.fullmatch(line):
            finish()
            current = dict(start=_seconds(matches[1]), end=_seconds(matches[2]))
            lines = []
        elif "-->" in line:
            raise ValueError(f"Invalid subtitle timing at line {i + 1}")
        elif current is not None:
            if line.isdigit() and lines and i + 1 < len(content) and _TIMING.fullmatch(content[i + 1].strip()):
                continue
            lines.append(line)
    finish()
    return rows


def parse_subtitles(path: Path) -> list[dict]:
    """Read UTF-8 / UTF-16 BOM SRT, VTT or JSON cues. Times are media seconds."""
    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("Subtitle file exceeds 16 MiB")
    raw = path.read_bytes()
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        text = raw.decode(encoding).strip()
    except UnicodeError as error:
        raise ValueError("Use UTF-8 subtitles or UTF-16 with BOM") from error
    if path.suffix.lower() == ".json" or text.startswith(("{", "[")):
        try:
            rows = json.loads(text)
        except (json.JSONDecodeError, RecursionError) as error:
            raise ValueError("Invalid subtitle JSON") from error
        if isinstance(rows, dict):
            rows = rows.get("segments", rows.get("cues"))
    else:
        rows = _read_timed_text(text)
    result = _validated(rows)
    if not result:
        raise ValueError("No usable timed subtitle cues")
    for cue in result:
        if "speaker" in cue:
            cue["speaker_source"] = "subtitle"
    return result


def _repeated_phrases(words: list[re.Match], cue: dict) -> list[dict]:
    """Only contiguous repeats within a cue. Preserve the cue's measured boundaries."""
    keys = [m[0].casefold() for m in words]
    found, pos = [], 0
    while pos < len(keys) - 1:
        for n in range(1, min(8, (len(keys) - pos) // 2) + 1):
            phrase = keys[pos:pos + n]
            count = 1
            while keys[pos + count * n:pos + (count + 1) * n] == phrase:
                count += 1
            if count >= 2:
                text = cue["text"][words[pos].start():words[pos + n - 1].end()]
                found.append(dict(start=cue["start"], end=cue["end"], text=text, count=count, type="phrase"))
                pos += n * count
                break
        else:
            pos += 1
    return found


_REASONS = {
    "capital": ("首都名称", "Capital"),
    "population": ("同年人口", "Population in the same year"),
    "gdp_usd": ("同年 GDP", "GDP in the same year"),
    "location": ("地点", "Location"),
    "time": ("时间", "Time"),
    "number": ("数值", "Quantity"),
}


def _conflicts(groups: list[list[dict]], cross_video: bool) -> list[dict]:
    # Two distinct recent positives suffice to find an unequal value. Keep
    # negatives separately so "not A" does not conflict with "B".
    result, previous = [], []
    for group in groups:
        current = defaultdict(lambda: ({}, {}))
        indexes = previous if cross_video else [current]
        for claim in group:
            rule = claim.get("assertion")
            if not rule:
                continue
            relation, subject, value = rule["relation"], rule["subject"], rule["value"]
            key = (relation, subject, rule.get("year"), rule.get("precision"))
            if re.search(r"^(?:我(?!们)|i\b|my\b)", subject):
                # A pitch cluster does not identify an individual.
                key += (claim.get("speaker") if claim.get("speaker_source") == "subtitle" else None,)
            for index in indexes:
                if key not in index:
                    continue
                positives, negatives = index[key]
                first = (positives if rule["negated"] else negatives).get(value)
                opposite = bool(first)
                if not first and not rule["negated"]:
                    first = next((positives[v] for v in reversed(positives) if v != value), None)
                if not first:
                    continue
                if opposite:
                    zh = "相近表述中出现肯定与否定，请核对上下文和说话人。"
                    en = "Similar wording with opposite polarity. Review context and speakers."
                else:
                    label, label_en = _REASONS[relation]
                    a = first["assertion"]["value"]
                    zh = f"{label}表述不一致（{a} / {value}），请核对对象和时间范围。"
                    en = f"{label_en} differs ({a} / {value}). Confirm the subject and period."
                result.append(dict(first=first, second=claim, reason=zh, reason_en=en, relation=relation))
                if len(result) >= _MAX_CONFLICTS:
                    return result
            positive, negative = current[key]
            if rule["negated"]:
                negative[value] = claim
            else:
                positive.pop(value, None)
                positive[value] = claim
                if len(positive) > 2:
                    positive.pop(next(iter(positive)))
        previous.append(current)
    return result


def compare(reports: list[dict]) -> list[dict]:
    """Compare claims across distinct videos without changing any original report."""
    groups, ids = [], set()
    for report in reports:
        if report["id"] in ids:
            continue
        ids.add(report["id"])
        groups.append([dict(c, video_id=report["id"], video_name=report["name"])
                       for c in report["claims"] if c.get("assertion")])
    return _conflicts(groups, True)


def analyze(cues: list[dict], duration: float, online: bool = False, progress=None, *,
            pauses: list[dict] | None = None, automatic_asr: bool = False,
            open_verify: bool = False) -> dict:
    """Acoustic pauses can adjust display boundaries. Only text determines external checks."""
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Media duration must be positive")
    emit = progress or (lambda *_: None)
    emit(0, "language")
    timed, claims, repetitions, repeats = [], [], [], {}
    covered = until = 0.0
    clipped = 0
    valid = [segment for cue in _validated(cues) for segment in _split_aligned(cue)]
    valid.sort(key=lambda c: c["start"])
    if len(valid) > _MAX_CUES:
        raise ValueError("Too many aligned segments")
    refined = _refine_starts(valid, pauses, duration, automatic_asr) if pauses else 0
    for i, cue in enumerate(valid):
        if i % max(1, len(valid) // 50) == 0:
            emit(i * 60 // len(valid), "language")
        if cue["start"] >= duration:
            continue
        if cue["end"] > duration:
            cue["end"] = duration
            cue.pop("words", None)
            clipped += 1
        start, end = cue["start"], cue["end"]
        covered += max(0.0, end - max(start, until))
        until = max(until, end)
        words = list(_WORD.finditer(cue["text"]))
        cue["unit"] = "char/min" if re.search(r"[\u3400-\u9fff]", cue["text"]) else "word/min"
        cue["rate"] = round(len(words) * 60 / (end - start), 1) if end - start >= 0.05 else None
        timed.append(cue)
        if len(repetitions) < 5000:
            repetitions.extend(_repeated_phrases(words, cue)[:5000 - len(repetitions)])
        for text in _SENTENCE.split(cue["text"]):
            text = text.strip()
            if not text or not _WORD.search(text):
                continue
            if len(claims) >= _MAX_CLAIMS:
                raise ValueError("Too many statements. Split this recording into shorter sections.")
            kind, rule = classify(text)
            sig = signals(text)
            claim = dict(id=f"c{len(claims)+1}", start=start, end=end, text=text,
                         kind=kind, cue_index=len(timed)-1)
            if sig["is_prediction"]:
                claim["is_prediction"] = True
            if sig["is_superlative"]:
                claim["is_superlative"] = True
            if sig["metrics"]:
                claim["metrics"] = sig["metrics"]
            if sig["entities"]:
                claim["entities"] = sig["entities"]
            if "original_start" in cue:
                claim.update(original_start=cue["original_start"], timing_source=cue["timing_source"])
            if rule:
                claim["assertion"] = rule
            if cue.get("speaker"):
                claim["speaker"] = cue["speaker"]
                claim["speaker_source"] = cue["speaker_source"]
            claims.append(claim)
            key = canonical(text), cue.get("speaker")
            count, first = repeats.get(key, (0, start))
            if count and len(repetitions) < 5000:
                repetitions.append(dict(start=start, end=end, text=text, count=count+1,
                                        first_start=first, type="statement"))
            repeats[key] = count+1, first

    emit(60, "language")
    conflicts = _conflicts([claims], False)
    verifier = Verifier(online, open_verify=open_verify)
    facts = [c for c in claims if c["kind"] == "fact"]
    checks = []
    for i, claim in enumerate(facts):
        percent = 65 + i * 35 // len(facts)
        if i % max(1, len(facts) // 35) == 0:
            emit(percent, "verify")
        checks.append(verifier.check(claim, lambda: emit(percent, "verify")))
    verified = sum(check["status"] != "insufficient" for check in checks)
    context_attached = sum(bool(check["sources"]) for check in checks)
    predictions = sum(bool(c.get("is_prediction")) for c in claims)
    superlatives = sum(bool(c.get("is_superlative")) for c in claims)
    unique_entities = sorted({e for c in claims for e in c.get("entities", [])})
    emit(100, "verify")
    return {
        "cues": timed, "claims": claims, "conflicts": conflicts, "checks": checks,
        "repetitions": repetitions, "coverage": round(min(1, covered / duration), 6),
        "language_quality": {
            "covered_seconds": round(covered, 3), "clipped_count": clipped,
            "refined_start_count": refined,
            "discarded_count": len(valid)-len(timed), "fact_count": len(facts), "checked_count": verified,
            "context_attached_count": context_attached,
            "prediction_count": predictions,
            "superlative_count": superlatives,
            "top_entities": unique_entities[:16],
            "evidence_coverage": round(verified / len(facts), 6) if facts else None,
            "conflict_limit_reached": len(conflicts) >= _MAX_CONFLICTS,
            "repetition_limit_reached": len(repetitions) >= 5000,
        },
    }
