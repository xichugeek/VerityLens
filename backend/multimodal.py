"""Cross-modal alignment between spoken claims, acoustic delivery and visual kinematics.

All signals are objective review markers derived from measured media and text.
They never estimate deception, intent, emotion, or credibility percentages.
"""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections import Counter
from statistics import median


def _med(values: list[float]) -> float | None:
    clean = [float(v) for v in values if v is not None and math.isfinite(v)]
    return round(median(clean), 3) if clean else None


def _slice_by_time(items: list[dict], times: list[float], start: float, end: float) -> list[dict]:
    if not items:
        return []
    lo = max(0, bisect_left(times, start) - 1)
    hi = min(len(items), bisect_right(times, end) + 1)
    return [items[i] for i in range(lo, hi) if times[i] <= end and items[i].get("end", times[i]) >= start]


def fuse(media: dict, analysis: dict) -> dict:
    """Align claims, verification records, acoustic telemetry, and visual landmarks."""
    duration = float(media.get("duration") or 0.0)
    cues = analysis.get("cues") or []
    claims = analysis.get("claims") or []
    conflicts = analysis.get("conflicts") or []
    checks = analysis.get("checks") or []
    repetitions = analysis.get("repetitions") or []

    audio_rows = media.get("audio") or []
    audio_times = [float(a["time"]) for a in audio_rows]
    pauses = media.get("pauses") or []
    events = media.get("events") or []
    event_times = [float(e["time"]) for e in events]
    frames = media.get("frames") or []
    frame_times = [float(f["time"]) for f in frames]
    landmarks = media.get("landmarks") or []
    landmark_times = [float(f["time"]) for f in landmarks]

    # Compute speaker/recording baselines from measured samples.
    active_dbs = [a["db"] for a in audio_rows if a.get("db") is not None and a["db"] > -60]
    base_db = _med(active_dbs)
    pitches = [a["pitch"] for a in audio_rows if a.get("pitch") is not None and a["pitch"] > 0]
    base_pitch = _med(pitches)
    rates = [c["rate"] for c in cues if c.get("rate") is not None and c["rate"] > 0]
    base_rate = _med(rates)
    rate_unit = cues[0].get("unit", "word/min") if cues else "word/min"
    pause_total = sum(max(0.0, float(p["end"]) - float(p["start"])) for p in pauses)
    pause_ratio = round(pause_total / duration, 4) if duration > 0 else 0.0

    yaws, pitch_angles, rolls, eye_ratios, mouth_ratios = [], [], [], [], []
    pose_series: list[tuple[float, float]] = []
    if landmarks:
        prev_wrists = None
        for lf in landmarks:
            for face in lf.get("faces") or []:
                if face.get("yaw_deg") is not None:
                    yaws.append(face["yaw_deg"])
                if face.get("pitch_deg") is not None:
                    pitch_angles.append(face["pitch_deg"])
                if face.get("roll_deg") is not None:
                    rolls.append(face["roll_deg"])
                if face.get("eye_ratio") is not None:
                    eye_ratios.append(face["eye_ratio"])
                if face.get("mouth_ratio") is not None:
                    mouth_ratios.append(face["mouth_ratio"])
            poses = lf.get("poses") or []
            if poses and len(poses[0].get("points") or []) >= 17:
                pts = poses[0]["points"]
                ls, rs, lw, rw = pts[11], pts[12], pts[15], pts[16]
                shoulder = math.hypot(ls[0] - rs[0], ls[1] - rs[1])
                if shoulder > 0.02 and (lw[2] >= 0.4 or rw[2] >= 0.4):
                    cur = (lw[0], lw[1], rw[0], rw[1])
                    if prev_wrists is not None:
                        disp = (math.hypot(cur[0] - prev_wrists[0], cur[1] - prev_wrists[1]) +
                                math.hypot(cur[2] - prev_wrists[2], cur[3] - prev_wrists[3])) / shoulder
                        pose_series.append((float(lf["time"]), round(disp, 4)))
                    prev_wrists = cur
                else:
                    prev_wrists = None
    else:
        for fr in frames:
            for face in fr.get("faces") or []:
                if face.get("roll_deg") is not None:
                    rolls.append(face["roll_deg"])

    base_gesture = _med([val for _, val in pose_series])
    pose_times = [t for t, _ in pose_series]

    baseline = {
        "rms_db": base_db,
        "pitch_hz": base_pitch,
        "speech_rate": base_rate,
        "rate_unit": rate_unit,
        "pause_ratio": pause_ratio,
        "head_yaw_deg": _med(yaws),
        "head_pitch_deg": _med(pitch_angles),
        "head_roll_deg": _med(rolls),
        "eye_ratio": _med(eye_ratios),
        "mouth_ratio": _med(mouth_ratios),
        "landmark_mode": "mediapipe" if landmarks else "opencv",
    }

    check_by_claim = {c["claim_id"]: c for c in checks}
    conflict_counts: Counter[str] = Counter()
    for pair in conflicts:
        for side in ("first", "second"):
            cid = pair.get(side, {}).get("id")
            if cid:
                conflict_counts[cid] += 1

    highlights = []
    synced_event_count = 0

    for claim in claims:
        start = float(claim["start"])
        end = float(claim["end"])
        cid = claim["id"]
        check = check_by_claim.get(cid)
        check_status = check["status"] if check else None
        check_reason_code = check.get("reason_code") if check else None
        has_sources = bool(check and check.get("sources"))
        c_conflicts = conflict_counts.get(cid, 0)
        is_pred = bool(claim.get("is_prediction"))
        is_super = bool(claim.get("is_superlative"))
        metrics = claim.get("metrics") or []
        entities = claim.get("entities") or []

        # Acoustic window alignment
        win_audio = _slice_by_time(audio_rows, audio_times, start, end)
        local_dbs = [a["db"] for a in win_audio if a.get("db") is not None and a["db"] > -80]
        local_pitches = [a["pitch"] for a in win_audio if a.get("pitch") is not None and a["pitch"] > 0]
        local_db = _med(local_dbs)
        local_pitch = _med(local_pitches)
        db_delta = round(local_db - base_db, 2) if (local_db is not None and base_db is not None) else None
        pitch_delta_st = (
            round(12.0 * math.log2(local_pitch / base_pitch), 2)
            if (local_pitch and base_pitch and local_pitch > 0 and base_pitch > 0)
            else None
        )

        # Pre-claim pause: longest quiet interval ending near claim start
        pre_pause = 0.0
        for p in pauses:
            ps, pe = float(p["start"]), float(p["end"])
            if start - 1.5 <= pe <= start + 0.35:
                pre_pause = max(pre_pause, round(pe - ps, 2))

        cue_idx = claim.get("cue_index")
        cue_rate = cues[cue_idx].get("rate") if (isinstance(cue_idx, int) and 0 <= cue_idx < len(cues)) else None
        rate_ratio = round(cue_rate / base_rate, 2) if (cue_rate and base_rate and base_rate > 0) else None

        # Visual / Landmark window alignment
        win_events = _slice_by_time(events, event_times, max(0.0, start - 0.5), end + 0.5)
        head_events = [e for e in win_events if e.get("type") == "head_motion"]
        scene_events = [e for e in win_events if e.get("type") in {"scene", "scene_cut", "motion"}]

        yaw_delta = pitch_angle_delta = roll_delta = gesture_ratio = None
        face_visible = False
        if landmarks:
            win_lm = _slice_by_time(landmarks, landmark_times, start, end)
            w_yaws = [f["yaw_deg"] for lf in win_lm for f in lf.get("faces") or [] if f.get("yaw_deg") is not None]
            w_pitches = [f["pitch_deg"] for lf in win_lm for f in lf.get("faces") or [] if f.get("pitch_deg") is not None]
            w_rolls = [f["roll_deg"] for lf in win_lm for f in lf.get("faces") or [] if f.get("roll_deg") is not None]
            face_visible = bool(w_yaws or w_pitches or w_rolls)
            if w_yaws and baseline["head_yaw_deg"] is not None:
                yaw_delta = round(max(abs(v - baseline["head_yaw_deg"]) for v in w_yaws), 1)
            if w_pitches and baseline["head_pitch_deg"] is not None:
                pitch_angle_delta = round(max(abs(v - baseline["head_pitch_deg"]) for v in w_pitches), 1)
            if w_rolls and baseline["head_roll_deg"] is not None:
                roll_delta = round(max(abs(v - baseline["head_roll_deg"]) for v in w_rolls), 1)
            if pose_series and base_gesture and base_gesture > 0:
                lo = bisect_left(pose_times, start)
                hi = bisect_right(pose_times, end)
                w_gest = [pose_series[i][1] for i in range(lo, hi)]
                if w_gest:
                    gesture_ratio = round((sum(w_gest) / len(w_gest)) / base_gesture, 2)
        else:
            win_fr = _slice_by_time(frames, frame_times, start, end)
            w_rolls = [f["roll_deg"] for fr in win_fr for f in fr.get("faces") or [] if f.get("roll_deg") is not None]
            face_visible = bool(w_rolls)
            if w_rolls and baseline["head_roll_deg"] is not None:
                roll_delta = round(max(abs(v - baseline["head_roll_deg"]) for v in w_rolls), 1)

        # Build transparent review tags & compute review salience (NEVER a deception score).
        tags: list[dict] = []
        priority = 0

        if check_status == "contradicted":
            priority += 45
            tags.append({"kind": "contradicted", "zh": "外部来源不符", "en": "Source conflict"})
        elif check_status == "supported":
            priority += 24
            tags.append({"kind": "supported", "zh": "外部来源支持", "en": "Source corroborated"})
        elif has_sources:
            priority += 14
            tags.append({"kind": "context", "zh": "已附百科背景", "en": "Reference context"})

        if c_conflicts:
            priority += 38
            tags.append({"kind": "conflict", "zh": f"存在 {c_conflicts} 处内部冲突", "en": f"{c_conflicts} internal conflict(s)"})

        if is_pred:
            priority += 10
            tags.append({"kind": "prediction", "zh": "未来预测/目标", "en": "Future prediction"})

        if is_super:
            priority += 10
            tags.append({"kind": "superlative", "zh": "绝对化/极值表述", "en": "Superlative claim"})

        if metrics:
            priority += 12
            tags.append({"kind": "metric", "zh": f"量化数值 · {metrics[0]}", "en": f"Figure · {metrics[0]}"})

        audio_tags: list[dict] = []
        vision_tags: list[dict] = []
        if db_delta is not None and abs(db_delta) >= 3.0:
            sign = "+" if db_delta > 0 else ""
            audio_tags.append({
                "kind": "audio",
                "zh": f"{'音量增强' if db_delta > 0 else '音量压低'} {sign}{db_delta:.1f} dB",
                "en": f"{'Vocal emphasis' if db_delta > 0 else 'Lower volume'} {sign}{db_delta:.1f} dB",
            })
        if pitch_delta_st is not None and abs(pitch_delta_st) >= 2.0:
            sign = "+" if pitch_delta_st > 0 else ""
            audio_tags.append({
                "kind": "audio",
                "zh": f"语调偏移 {sign}{pitch_delta_st:.1f} 半音",
                "en": f"Pitch shift {sign}{pitch_delta_st:.1f} st",
            })
        if pre_pause >= 0.55:
            audio_tags.append({
                "kind": "audio",
                "zh": f"陈述前停顿 {pre_pause:.1f}s",
                "en": f"Pre-claim pause {pre_pause:.1f}s",
            })
        if rate_ratio is not None and (rate_ratio >= 1.28 or rate_ratio <= 0.72):
            audio_tags.append({
                "kind": "audio",
                "zh": f"语速{'加快' if rate_ratio > 1 else '放缓'} ({rate_ratio:.2f}×)",
                "en": f"Speech rate {'faster' if rate_ratio > 1 else 'slower'} ({rate_ratio:.2f}×)",
            })
        if yaw_delta is not None and yaw_delta >= 12.0:
            vision_tags.append({
                "kind": "vision",
                "zh": f"头部偏航变化 {yaw_delta:.1f}°",
                "en": f"Head yaw shift {yaw_delta:.1f}°",
            })
        elif pitch_angle_delta is not None and pitch_angle_delta >= 10.0:
            vision_tags.append({
                "kind": "vision",
                "zh": f"头部俯仰变化 {pitch_angle_delta:.1f}°",
                "en": f"Head pitch shift {pitch_angle_delta:.1f}°",
            })
        elif head_events:
            vision_tags.append({"kind": "vision", "zh": "同步头部动作变化", "en": "Concurrent head motion"})
        elif gesture_ratio is not None and gesture_ratio >= 1.45:
            vision_tags.append({
                "kind": "vision",
                "zh": f"手势幅度增强 ({gesture_ratio:.1f}×)",
                "en": f"Elevated hand gesture ({gesture_ratio:.1f}×)",
            })
        elif scene_events:
            vision_tags.append({"kind": "vision", "zh": "画面切换/动作峰值", "en": "Scene/motion peak"})

        av_markers = len(audio_tags) + len(vision_tags)
        tags.extend(vision_tags[:1])
        tags.extend(audio_tags[:2])

        if av_markers:
            synced_event_count += 1
            priority += min(20, av_markers * 7)

        if priority >= 14 and tags:
            highlights.append({
                "claim_id": cid,
                "start": start,
                "end": end,
                "text": claim["text"],
                "kind": claim["kind"],
                "priority": priority,
                "is_prediction": is_pred,
                "is_superlative": is_super,
                "metrics": metrics,
                "entities": entities,
                "check_status": check_status,
                "check_reason_code": check_reason_code,
                "conflict_count": c_conflicts,
                "audio": {
                    "db_delta": db_delta,
                    "pitch_delta_st": pitch_delta_st,
                    "pre_pause_s": pre_pause if pre_pause > 0 else None,
                    "rate_ratio": rate_ratio,
                },
                "vision": {
                    "face_visible": face_visible,
                    "yaw_delta": yaw_delta,
                    "pitch_delta": pitch_angle_delta,
                    "roll_delta": roll_delta,
                    "gesture_ratio": gesture_ratio,
                    "event_count": len(head_events) + len(scene_events),
                },
                "tags": tags[:6],
            })

    # Keep top 16 most salient moments, then sort chronologically for easy timeline review.
    highlights.sort(key=lambda item: (-item["priority"], item["start"]))
    top_highlights = sorted(highlights[:16], key=lambda item: item["start"])

    # Aggregate breakdown for Executive Truth Summary.
    kind_counts = Counter(c["kind"] for c in claims)
    pred_count = sum(bool(c.get("is_prediction")) for c in claims)
    super_count = sum(bool(c.get("is_superlative")) for c in claims)
    metric_count = sum(bool(c.get("metrics")) for c in claims)
    entity_counts = Counter(e for c in claims for e in c.get("entities") or [])

    supported = sum(c["status"] == "supported" for c in checks)
    contradicted = sum(c["status"] == "contradicted" for c in checks)
    context_found = sum(c["status"] == "insufficient" and bool(c.get("sources")) for c in checks)
    unverified = sum(c["status"] == "insufficient" and not c.get("sources") for c in checks)

    source_hosts = sorted({
        s.get("title", "").split(" • ")[0]
        for c in checks for s in c.get("sources") or []
        if s.get("title")
    })

    if not cues:
        headline_zh = "已完成音视频信号提取，导入或云端转写字幕后即可生成完整多模态核查结论。"
        headline_en = "Audiovisual signals extracted. Import or transcribe timed captions to enable full multimodal verification."
    else:
        parts_zh = [f"共提取 {len(claims)} 条陈述（事实类 {kind_counts['fact']} 条，其中含未来预测/目标 {pred_count} 条、量化表述 {metric_count} 条）"]
        parts_en = [f"Extracted {len(claims)} statements ({kind_counts['fact']} factual, including {pred_count} forward-looking predictions and {metric_count} quantitative figures)"]
        if conflicts:
            parts_zh.append(f"检出 {len(conflicts)} 处内部潜在冲突")
            parts_en.append(f"{len(conflicts)} internal potential conflict(s)")
        if supported or contradicted or context_found:
            parts_zh.append(f"外部公开来源核对：支持 {supported} 条、不符 {contradicted} 条、附参考背景 {context_found} 条")
            parts_en.append(f"External public sources: {supported} supported, {contradicted} contradicted, {context_found} with reference context")
        if top_highlights:
            parts_zh.append(f"跨模态聚焦 {len(top_highlights)} 个高优先级复核时刻")
            parts_en.append(f"{len(top_highlights)} cross-modal review highlight(s)")
        headline_zh = "；".join(parts_zh) + "。"
        headline_en = "; ".join(parts_en) + "."

    truth_summary = {
        "headline_zh": headline_zh,
        "headline_en": headline_en,
        "claim_breakdown": {
            "total": len(claims),
            "fact": kind_counts["fact"],
            "opinion": kind_counts["opinion"],
            "speculation": kind_counts["speculation"],
            "insufficient": kind_counts["insufficient"],
            "prediction": pred_count,
            "superlative": super_count,
            "with_metrics": metric_count,
        },
        "verification": {
            "total_facts": len(checks),
            "supported": supported,
            "contradicted": contradicted,
            "context_found": context_found,
            "unverified": unverified,
            "sources_used": source_hosts,
        },
        "consistency": {
            "conflicts": len(conflicts),
            "repetitions": len(repetitions),
        },
        "multimodal": {
            "landmark_mode": baseline["landmark_mode"],
            "highlight_count": len(top_highlights),
            "synced_claims": synced_event_count,
            "baseline": baseline,
        },
        "top_entities": [{"name": name, "count": count} for name, count in entity_counts.most_common(12)],
    }

    return {
        "truth_summary": truth_summary,
        "multimodal_highlights": top_highlights,
    }
