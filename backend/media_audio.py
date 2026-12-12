"""Streaming signal measurements and conservative acoustic grouping. No ASR."""
from __future__ import annotations

import math

import numpy as np

RATE = 16000
WINDOW = 800   # 50 ms
STEP = WINDOW / RATE
_NFFT = 1024
_BANDS = 26
_COEFFICIENTS = 8
_HANN = np.hanning(WINDOW)


def _mel_filters() -> np.ndarray:
    """Triangular filters spaced uniformly in mel frequency on 160–5600 Hz."""
    hz = np.fft.rfftfreq(_NFFT, 1 / RATE)
    edges = 700 * np.expm1(np.linspace(np.log1p(160 / 700), np.log1p(5600 / 700), _BANDS + 2))
    ramps = (hz - edges[:-1, None]) / np.diff(edges)[:, None]
    return np.maximum(0.0, np.minimum(ramps[:-1], 1 - ramps[1:]))


_MEL = _mel_filters()
# Smooth across adjacent harmonics to reduce pitch leakage into the envelope.
# Convolving the fixed filters here avoids a convolution on every audio frame.
_KERNEL = np.exp(-0.5 * (np.arange(-41, 42) * (RATE / _NFFT) / 160) ** 2)
_SMOOTH_MEL = np.array([np.convolve(row, _KERNEL / _KERNEL.sum(), mode="same") for row in _MEL])
_DCT = np.sqrt(2 / _BANDS) * np.cos(
    np.pi / _BANDS * np.arange(1, _COEFFICIENTS + 1)[:, None] * (np.arange(_BANDS) + 0.5))


def _envelopes(frames: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return a broadband mask and level-independent pooled spectral shape."""
    x = frames - frames.mean(axis=1, keepdims=True)
    power = np.abs(np.fft.rfft(x * _HANN, n=_NFFT, axis=1)) ** 2
    bands = np.einsum("ij,kj->ik", power, _MEL)
    peak = np.maximum(bands.max(axis=1, keepdims=True), 1e-12)
    # Reject narrow tones, even where tiny FFT sidelobes spread across bands.
    broad = ((bands > peak * 0.005).sum(axis=1) >= 7) & (bands.sum(axis=1) > 1.7 * peak[:, 0])
    shape = np.einsum("ij,kj->ik", power[broad], _SMOOTH_MEL)
    log_power = np.log(np.maximum(shape / np.maximum(shape.max(axis=1, keepdims=True), 1e-12), 1e-5))
    # DCT-II coefficients 1–8. Omitting C0 removes the overall level.
    return broad, np.einsum("ij,kj->ik", log_power, _DCT)


def _pitch(frames: np.ndarray) -> np.ndarray:
    """Fundamental-frequency estimate from overlap-normalized autocorrelation."""
    x = frames - frames.mean(axis=1, keepdims=True)
    spectrum = np.fft.rfft(x, n=2 * WINDOW, axis=1)
    ac = np.fft.irfft(np.abs(spectrum) ** 2, axis=1)
    lags = np.arange(0, int(RATE / 65) + 2)
    energy = np.concatenate((np.zeros((len(x), 1)), np.cumsum(x ** 2, axis=1)), axis=1)
    left = energy[:, WINDOW - lags]
    right = energy[:, -1:] - energy[:, lags]
    scores = ac[:, lags] / np.sqrt(np.maximum(left * right, 1e-15))
    # Select the shortest strong peak rather than its double-period harmonic.
    peaks = (scores >= np.roll(scores, -1, axis=1)) & (scores > np.roll(scores, 1, axis=1))
    peaks[:, :round(RATE / 450)] = False
    peaks[:, -1] = False
    values = np.where(peaks, scores, 0.0)
    ok = values > np.maximum(0.64, values.max(axis=1, keepdims=True) * 0.9)
    chosen = np.argmax(ok, axis=1)
    valid = ok.any(axis=1) & (energy[:, -1] / WINDOW > 1e-6)
    return np.where(valid, RATE / np.maximum(chosen, 1), 0.0)


def _db(energy):
    return 10.0 * np.log10(np.maximum(1e-12, energy))


def _groups(audio: list[dict], mfcc: np.ndarray, support: np.ndarray, step: float):
    """Abstain unless pitch and held-out spectral shape agree over time."""
    indices = [i for i, x in enumerate(audio) if support[i] >= 2 and x["pitch"] and x["db"] >= -48]
    summary = {"method": "pitch_mfcc", "eligible_windows": len(indices)}

    def finish(status, runs=None):
        return runs or [], dict(summary, status=status)

    if step > 0.75:
        return finish("coarse_windows")
    if len(indices) < 16:
        return finish("insufficient_voicing")
    notes = 12 * np.log2(np.array([audio[i]["pitch"] for i in indices]))
    centers = np.percentile(notes, [20, 80])
    for _ in range(12):
        split = notes > centers.mean()
        if not split.any() or split.all():
            return finish("ambiguous_pitch")
        new = np.array([np.median(notes[~split]), np.median(notes[split])])
        if np.allclose(new, centers):
            break
        centers = new
    separation = centers[1] - centers[0]
    if (separation < 2.5 or min(split.sum(), (~split).sum()) < max(6, len(notes) * 0.15)
            or np.percentile(notes[~split], 85) + 1 >= np.percentile(notes[split], 15)
            or any(np.ptp(np.percentile(notes[mask], [10, 90])) > max(3.5, 0.85 * separation)
                   for mask in (split, ~split))):
        return finish("ambiguous_pitch")

    # Within each pitch group, alternate two-bin blocks between reference and
    # validation. A window never participates in its own spectral reference.
    envelope = mfcc[indices] / support[indices, None]
    fold = np.zeros(len(split), dtype=bool)
    for mask in (split, ~split):
        fold[mask] = np.arange(mask.sum()) // 2 % 2
    keep = np.zeros(len(split), dtype=bool)
    for test in (fold, ~fold):
        low, high = (np.median(envelope[mask & ~test], axis=0) for mask in (~split, split))
        if np.linalg.norm(high - low) / math.sqrt(_BANDS) < 0.9:
            return finish("weak_envelope")
        d_low = np.linalg.norm(envelope - low, axis=1)
        d_high = np.linalg.norm(envelope - high, axis=1)
        agree = np.where(split, d_high < 0.8 * d_low, d_low < 0.8 * d_high)
        if any(agree[test & mask].mean() < 0.7 for mask in (split, ~split)):
            return finish("unstable_envelope")
        keep[test] = agree[test]

    runs = []
    for j, cluster, accepted in zip(indices, split, keep):
        if not accepted:
            continue
        row = audio[j]
        label = "B" if cluster else "A"
        if runs and runs[-1]["group"] == label and row["time"] - runs[-1]["end"] <= 0.30:
            runs[-1]["end"] = row["end"]
            runs[-1]["windows"] += 1
        else:
            runs.append({"start": row["time"], "end": row["end"], "group": label, "windows": 1})
    runs = [r for r in runs if r["end"] - r["start"] >= 1.0 and r["windows"] >= 3]
    switches = sum(a["group"] != b["group"] for a, b in zip(runs, runs[1:]))
    if switches < 2:
        return finish("insufficient_turns")
    return finish("candidate_groups", runs)


def assign_speakers(cues: list[dict], media: dict) -> list[dict]:
    """Annotate only unlabeled cues strongly overlapping one acoustic group."""
    groups = sorted(media.get("acoustic_groups", []), key=lambda r: r["end"])
    ends = np.array([r["end"] for r in groups])
    annotated = []
    for cue in cues:
        row = dict(cue)
        if groups and not cue.get("speaker"):
            start, end = float(cue["start"]), float(cue["end"])
            overlap = {"A": 0.0, "B": 0.0}
            for idx in range(int(ends.searchsorted(start, side="right")), len(groups)):
                run = groups[idx]
                if run["start"] >= end:
                    break
                overlap[run["group"]] += min(end, run["end"]) - max(start, run["start"])
            total = sum(overlap.values())
            best = max(overlap, key=overlap.get)
            if total > 0 and total >= (end - start) * 0.4 and overlap[best] >= 0.85 * total:
                row.update(speaker=best, speaker_source="acoustic_cluster")
        annotated.append(row)
    return annotated


def _pauses(db: np.ndarray, step: float, end: float, threshold: float) -> list[dict]:
    edges = np.diff(np.r_[False, db < threshold, False].astype(np.int8))
    gaps = []
    for i, j in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        a, b = i * step, min(j * step, end)
        if b - a >= 0.35 - 1e-8:
            gaps.append({"start": round(float(a), 3), "end": round(float(b), 3)})
    return gaps


def analyze_audio(stream, duration: float, progress) -> dict:
    quality = dict(rms_db=None, peak_db=None, clipping_pct=None, pitch_median_hz=None,
                   pause_threshold_db=None, audio_duration=0.0)
    empty = {"quality": quality, "waveform": [], "audio": [], "pauses": [],
             "events": [], "acoustic_groups": [],
             "acoustic_grouping": {"method": "pitch_mfcc", "eligible_windows": 0, "status": "no_audio"}}
    if stream is None:
        return empty

    # Duration-dependent binning bounds result size. Every sample contributes to
    # power, peak, clipping and silence. Only the pitch observations are thinned.
    length = math.ceil(duration / STEP)
    peak_stride = max(1, math.ceil(length / 24000))
    power_stride = max(1, math.ceil(length / 240000))
    audio_stride = max(5, math.ceil(length / 15000))
    pitch_stride = max(1, audio_stride // 5)
    amplitudes = np.zeros(math.ceil(length / peak_stride))
    power = np.zeros(math.ceil(length / power_stride))
    weights = np.zeros(len(power), dtype=int)
    energy = np.zeros(math.ceil(length / audio_stride))
    counts = np.zeros(len(energy), dtype=int)
    pitches = [[] for _ in energy]
    mfcc = np.zeros((len(energy), _COEFFICIENTS))
    support = np.zeros(len(energy), dtype=int)
    samples = clipped = 0
    for base in range(0, length, 100):
        raw = stream.read(WINDOW * 2 * min(100, length - base))
        if not raw:
            break
        x = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768
        samples += len(x)
        clipped += np.count_nonzero(np.abs(x) >= 0.999)
        padded = np.pad(x, (0, -len(x) % WINDOW)).reshape(-1, WINDOW)
        size = np.full(len(padded), WINDOW)
        size[-1] -= padded.size - len(x)
        idx = np.arange(len(padded)) + base
        sums = np.sum(padded ** 2, axis=1)
        np.maximum.at(amplitudes, idx // peak_stride, np.max(np.abs(padded), axis=1))
        np.add.at(power, idx // power_stride, sums)
        np.add.at(weights, idx // power_stride, size)
        np.add.at(energy, idx // audio_stride, sums)
        np.add.at(counts, idx // audio_stride, size)
        active = (idx % pitch_stride == 0) & (sums / size > 1e-6)
        if active.any():
            pitch_hz = _pitch(padded[active])
            voiced = pitch_hz > 0
            bins = idx[active][voiced] // audio_stride
            for group, pitch in zip(bins, pitch_hz[voiced]):
                pitches[group].append(pitch)
            if voiced.any() and audio_stride * STEP <= 0.75:
                broad, features = _envelopes(padded[active][voiced])
                np.add.at(mfcc, bins[broad], features)
                np.add.at(support, bins[broad], 1)
        progress(35 + min(19, int(samples / RATE / duration * 20)), "audio")
    # AAC encoder padding may extend the final packet past the MP4 duration.
    while stream.read(65536):
        pass
    if not samples:
        return empty
    end = min(samples / RATE, duration)
    db = _db(power[weights > 0] / weights[weights > 0])
    threshold = float(np.clip(np.percentile(db, 90) - 28, -55, -34))
    pauses = _pauses(db, power_stride * STEP, end, threshold)
    audio = []
    step = audio_stride * STEP
    for i in np.flatnonzero(counts):
        level = _db(energy[i] / counts[i])
        pitch = round(float(np.median(pitches[i])), 1) if pitches[i] and level > threshold else None
        audio.append({"time": round(float(i * step), 3), "end": round(float(min((i + 1) * step, end)), 3),
                      "db": round(float(level), 2), "pitch": pitch})
    voiced = [x["pitch"] for x in audio if x["pitch"] is not None]
    peak = float(amplitudes.max())
    quality.update(
        rms_db=round(float(_db(energy.sum() / samples)), 2),
        peak_db=round(float(_db(peak ** 2)), 2),
        clipping_pct=round(100 * clipped / samples, 5),
        pitch_median_hz=round(float(np.median(voiced)), 1) if voiced else None,
        pause_threshold_db=round(threshold, 2), audio_duration=round(end, 3))
    events = [{"time": gap["start"], "end": gap["end"], "type": "pause",
               "text": f"低音量区间 {gap['end'] - gap['start']:.2f} 秒",
               "text_en": f"Low audio level for {gap['end'] - gap['start']:.2f} s"} for gap in pauses]
    runs, grouping = _groups(audio, mfcc, support, step)
    return {"quality": quality, "waveform": np.round(amplitudes / (peak or 1), 4).tolist(),
            "audio": audio, "pauses": pauses, "events": events, "acoustic_groups": runs,
            "acoustic_grouping": grouping}
