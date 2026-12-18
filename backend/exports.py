"""Render a self-contained, printable snapshot. No user HTML and no remote assets."""
import os
import shutil
import threading
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright

pdf_lock = threading.Semaphore(1)


def browser_options():
    path = os.getenv("VERITY_BROWSER") or shutil.which("chromium") or shutil.which("google-chrome")
    if path:
        return {"executable_path": path}
    for key, browser, channel in [
        ("PROGRAMFILES", "Google/Chrome/Application/chrome.exe", "chrome"),
        ("PROGRAMFILES(X86)", "Microsoft/Edge/Application/msedge.exe", "msedge"),
        ("LOCALAPPDATA", "Google/Chrome/Application/chrome.exe", "chrome")
    ]:
        if (Path(os.environ.get(key, ".")) / browser).is_file():
            return {"channel": channel}
    return {}


def pdf(html):
    with pdf_lock, sync_playwright() as runtime:
        browser = runtime.chromium.launch(**browser_options())
        try:
            page = browser.new_page(java_script_enabled=False, offline=True)
            page.set_content(html)
            return page.pdf(format="A4", print_background=True, display_header_footer=True,
                            margin=dict(top="14mm", bottom="18mm", left="15mm", right="15mm"),
                            header_template="<div></div>",
                            footer_template='<div style="font:9px Arial;margin:auto;color:#57768e">VERITYLENS'
                            ' &nbsp; / &nbsp; <span class="pageNumber"></span> · <span class="totalPages"></span></div>')
        finally:
            browser.close()


CSS = """
*{box-sizing:border-box}body{max-width:860px;margin:auto;padding:40px;color:#112c42;font:14px/1.55
'Segoe UI','Microsoft YaHei','Noto Sans CJK SC',sans-serif}header{background:#092036;color:white;
padding:26px;border-radius:12px}b,time{color:#007989}header b{color:#61edee;letter-spacing:2px}
h1{font-size:25px;line-height:1.3;margin:12px 0}h2{margin:24px 0 8px;
font-size:17px;break-after:avoid;border-bottom:2px solid #a2dce1;padding-bottom:5px}
p{margin:3px 0}article{padding:10px 0;border-bottom:1px solid #dae4eb;break-inside:avoid}
code,time{font:12px/1.5 Consolas,monospace}small{color:#4a677a}time{margin-right:14px}
section{margin:16px 0;display:flex;gap:8px}section div{background:#e9f6f8;flex:1;padding:12px;border-radius:6px}
strong{display:block;font-size:21px}a{color:#00668d}body{overflow-wrap:anywhere}
aside{padding:12px 15px;background:#f3f6fa;border-left:3px solid #2298ac}
@media print{body{padding:0;font-size:11.5px;print-color-adjust:exact}h1{font-size:22px}h2{margin-top:15px}
article{padding:6px 0}header{padding:16px}section{margin:10px 0}section div{padding:8px}}
"""


def stamp(seconds):
    ms = round(seconds * 1000)
    return f"<time>{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02}.{ms%1000:03}</time>"


def document(data, en=False, port=8765):
    def tr(zh, eng):
        return eng if en else zh

    def esc(text):
        return escape(str(text)) if text is not None else "—"

    def section(zh, eng, count):
        yield f"<h2>{tr(zh, eng)} · {count}</h2>"
        if not count:
            yield "<small>" + tr("无可列出的结果", "No records") + "</small>"

    def link(at):
        if not data.get("id"):
            return stamp(at)
        url = f'http://127.0.0.1:{int(port)}/#job={esc(data["id"])}&amp;t={float(at):.3f}'
        return f'<a href="{url}" target="_blank" rel="noopener noreferrer">{stamp(at)}</a>'

    def line(entry):
        return f'<p>{link(entry["start"])}{esc(entry["text"])}</p>'

    media = data["media"]
    q = media["quality"]
    known = sum(r["status"] != "insufficient" for r in data["checks"])
    lang = "en" if en else "zh-CN"
    parts = [f'<!doctype html><html lang="{lang}"><meta charset="utf-8"><title>VerityLens</title>',
             f'<style>{CSS}</style><body><header><b>VERITYLENS &nbsp; / &nbsp; EVIDENCE REPORT</b>',
             f'<h1>{esc(data["name"])}</h1>{esc(data["project"])} · {esc(data["created_at"])}',
             f'<br>{media["width"]} × {media["height"]} · {media["fps"]:.2f} fps · {media["duration"]:.2f} s</header>',
             '<section>']
    for label, value in [
        (tr("字幕时间覆盖", "Timed text"), f'{100*data["coverage"]:.1f}%'),
        (tr("陈述", "Statements"), len(data["claims"])),
        (tr("潜在冲突", "Conflicts"), len(data["conflicts"])),
        (tr("有来源判定 / 事实", "Resolved / factual"), f'{known} / {len(data["checks"])}')]:
        parts.append(f'<div>{label}<strong>{value}</strong></div>')
    parts.append("</section>")
    warning = tr("字幕和说话人标签可能有误。冲突需对照原片、主体及时间范围复核。音视频特征仅供观察，不能据此判断诚实程度、意图或心理状态。",
                 "Review wording, speaker labels, subjects and time scopes against the original. "
                 "Audiovisual features cannot establish honesty, intent or mental state.")
    if not data["cues"]:
        warning += tr(" 未取得有效字幕，无法开展语言分析。", " No usable transcript. Language analysis unavailable.")
    if not data["online"] and not data.get("open_verify"):
        warning += tr(" 联网核查已关闭。", " External checks disabled.")
    parts.append(f'<aside>{warning}</aside>')
    if summary := data.get("truth_summary"):
        headline = summary.get("headline_en" if en else "headline_zh", "")
        if headline:
            parts.append("<h2>" + tr("多模态核查摘要", "Multimodal Truth Briefing") + "</h2>")
            parts.append(f"<p>{esc(headline)}</p>")
        entities = summary.get("top_entities") or []
        if entities:
            ent_str = " · ".join(f'{e["name"]} ({e["count"]})' for e in entities[:10])
            parts.append(f'<p><small>{tr("核心实体", "Key entities")}:</small> {esc(ent_str)}</p>')
    highlights = data.get("multimodal_highlights") or []
    if highlights:
        parts.extend(section("跨模态聚焦复核时刻", "Cross-modal review highlights", len(highlights)))
        for h in highlights:
            tag_str = " · ".join(esc(tg["en" if en else "zh"]) for tg in h.get("tags") or [])
            parts.append("<article>" + line(h) + f"<small>{tag_str}</small></article>")
    parts.extend(section("待复核的陈述对", "Statements to reconcile", len(data["conflicts"])))
    for item in data["conflicts"]:
        parts.append("<article>" + line(item["first"]) + line(item["second"]) +
                     "<small>" + esc(item["reason_en" if en else "reason"]) + "</small></article>")
    parts.extend(section("事实与来源", "Claims and evidence", len(data["checks"])))
    for item in data["checks"]:
        status = dict(supported=tr("来源支持", "Supported"), contradicted=tr("来源不符", "Contradicted"),
                      insufficient=tr("证据不足", "Insufficient evidence"))[item["status"]]
        parts.append("<article>" + line(item) + f'<b>{status}</b> · {esc(item["reason_en" if en else "reason"])}')
        for source in item["sources"]:
            url = esc(source["url"])
            parts.append(f'<p><a href="{url}">{esc(source["title"])}</a> · {esc(source["retrieved_at"])}</p>'
                         f'<small>{url}</small><p><code>{esc(source["excerpt"])}</code></p>'
                         f'<small>SHA-256 {esc(source["sha256"])}</small>')
        parts.append("</article>")
    if ai := data.get("enhancement"):
        parts.extend(section("模型观察，待核实", "Unverified model notes", len(ai["observations"])))
        parts.append(f'<p>{esc(ai["model"])}</p>')
        parts.extend("<article>" + line(r) + "</article>" for r in ai["observations"])
    parts.extend(section("陈述时间轴", "Statement timeline", len(data["claims"])))
    kinds = dict(fact=tr("事实陈述", "Factual claim"), opinion=tr("观点", "Opinion"),
                 speculation=tr("推测", "Speculation"), insufficient=tr("证据不足", "Insufficient"))
    for c in data["claims"]:
        parts.append(f'<article>{link(c["start"])}<b>{kinds[c["kind"]]}</b> '
                     f'{esc(c.get("speaker", ""))} &nbsp; {esc(c["text"])}</article>')
    wave = media.get("waveform", [])
    if wave:
        bars = []
        for index in range(320):
            peak = max(wave[index*len(wave)//320:(index+1)*len(wave)//320], default=0)
            h = min(30, max(.75, round(peak * 30, 2)))
            bars.append(f'<rect x="{2*index}" y="{32-h}" width="1.4" height="{2*h}"/>')
        parts.append('<div style="break-inside:avoid"><h2>' + tr("归一化音频波形", "Normalized audio peaks") +
                     '</h2><svg viewBox="0 0 640 64" fill="#007989" width="100%">' + "".join(bars) +
                     f'</svg><small>0 s &nbsp; / &nbsp; {media["duration"]:.2f} s</small></div>')
    parts.append("<h2>" + tr("质量与可追溯信息", "Quality and provenance") + "</h2>")
    for label, value in [
        (tr("字幕来源", "Transcript origin"), data.get("transcript_source")),
        (tr("视觉采样频率 Hz", "Visual sampling Hz"), q["visual_fps"]),
        (tr("画面亮度均值 / 锐度中位数", "Mean brightness / median sharpness"), f'{q["brightness"]} / {q["sharpness"]}'),
        (tr("检出人脸的画面比例 %", "Frames with face detections %"), q["face_coverage_pct"]),
        (tr("眨眼候选次数", "Possible blink count"), q["blink_candidates"]),
        (tr("音频 RMS dBFS", "Audio RMS dBFS"), q.get("rms_db")),
        (tr("基频中位数 Hz", "Median pitch Hz"), q.get("pitch_median_hz")),
        (tr("低音量区间数", "Low volume intervals"), len(media["pauses"])),
        (tr("原视频 SHA-256", "Source SHA-256"), data["sha256"])]:
        parts.append(f'<p><small>{label}</small> &nbsp; {esc(value)}</p>')
    if rows := media.get("landmarks"):
        faces = sum(bool(frame["faces"]) for frame in rows)
        poses = sum(bool(frame["poses"]) for frame in rows)
        parts.append(f'<p>MediaPipe · {float(media.get("landmark_fps") or 0):.2f} Hz · {tr("人脸检出帧", "Face frames")} '
                     f'{faces}/{len(rows)} · {tr("肢体检出帧", "Pose frames")} {poses}/{len(rows)}</p>')
    parts.append("<p>" + tr("抽样会漏掉快速动作，低音量不等于停顿。横线表示缺少有效样本。字幕覆盖按时间并集计算。外部数据仅覆盖部分国家指标。",
                            "Sampling can miss brief actions. Low volume need not mean silence. Dashes indicate unavailable "
                            "measurements. Timed coverage counts the union of cue intervals. External data is limited to selected country indicators.") + "</p>")
    return "".join(parts) + "</body></html>"


def guide():
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>VerityLens · Transcription</title>
<style>{CSS}</style><body><header><b>VERITYLENS</b><h1>语音转写 · Transcription</h1></header>
<h2>本地导入 / Local import</h2>添加 UTF-8 的 SRT、WebVTT 或 JSON 时间轴。无字幕时仅分析画面与声音特征。
<p>Import SRT, WebVTT or JSON. Without timed text only audio and visual features are measured.</p>
<pre>[{{"start":0.4,"end":2.3,"speaker":"A","text":"Hello"}}]</pre>
<h2>Google Colab · XichuColab MCP</h2>
<p>配置好 XichuColab 后，新建任务时可授权上传单声道音频。T4 预计每小时 1.07–1.32 CU，短片约 0.1–0.5 CU，以实际账单为准。
单独勾选 MediaPipe 才发送缩小的无声画面，最多 1200 帧，仍可能识别出人物。运行前检查余额和实例，任务结束后请求释放并核账。若中断或未确认关机，请立即在 Colab 面板核实。</p>
<p>With XichuColab configured, opt in on import to send mono audio to a T4 runtime. An independent MediaPipe option sends up to 1,200 silent, downsampled frames. People may remain identifiable.
Estimated 1.07–1.32 CU/hour. Check the dashboard after any interruption. Speaker clusters are approximate.</p>
<h2>增强分析 / Model review</h2>付费模式只发送经确认的字幕文字。模型备注需独立复核。<p>Paid review sends approved text only. Check model notes independently.</p></body></html>"""
