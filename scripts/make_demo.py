"""Build illustrated test media from cloud-generated benchmark audio, without inference."""
import json
import shutil
import subprocess
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright
from backend.exports import browser_options
from backend.media import _binary

base = Path(__file__).resolve().parents[1]
fixtures = base / "output/fixtures"
dest = base / "demo"
logo = (base / "frontend/public/logo.svg").read_text()
dest.mkdir(exist_ok=True)


def card(lang, cue, i):
    dark = i % 2 == 0
    text = escape(cue["text"])
    axis = "#41e6fe" if dark else "#00708a"
    bg = "#0a1425" if dark else "#f4f8fa"
    ink = "#f0f9ff" if dark else "#10223e"
    rings = "".join(f'<ellipse cx="970" cy="352" rx="{122+v*3}" ry="227" transform="rotate({v*4},970,352)" '
                    f'fill="none" stroke="{axis}" stroke-width="1.1" opacity=".7"/>' for v in range(40))
    bars = "".join(f'<rect x="{72+v*55}" y="600" width="46" height="6" rx="2" fill="{axis}" '
                   f'opacity="{1 if v <= i else .23}"/>' for v in range(7))
    title = "合成语音测试样片" if lang == "zh" else "SYNTHETIC SPEECH TEST"
    return f"""<style>body{{margin:0;color:{ink};font:26px Arial,'Microsoft YaHei','Noto Sans CJK SC',sans-serif;
    background:radial-gradient(circle at 78% 50%,{axis}22,transparent 40%),{bg}}}
    main{{position:absolute;left:72px;top:226px;width:628px}}
    h1{{font-size:64px;line-height:1.3;letter-spacing:-2px;margin-top:18px}}
    b{{font:600 18px Consolas,monospace;color:{axis};letter-spacing:3px}}
    header{{position:absolute;top:64px;left:72px;display:flex;align-items:center;gap:13px;font-weight:bold}}
    header svg{{width:44px}}aside{{position:absolute;right:76px;top:76px;font-weight:500;font-size:20px;
    letter-spacing:3px}}footer{{position:absolute;left:72px;top:620px;font:22px Consolas,monospace}}</style>
    <svg viewBox="0 0 1280 720" width="1280" height="720">{rings}{bars}</svg>
    <header>{logo}VerityLens</header><aside>{title}</aside>
    <main><b>{'陈述' if lang == 'zh' else 'STATEMENT'} &nbsp; 0{i+1} / 07</b><h1>{text}</h1></main>
    <footer>{lang.upper()} &nbsp;·&nbsp; {cue['start']:.3f} s</footer>"""


def srt(t):
    ms = round(t * 1000)
    return f"00:00:{ms//1000:02},{ms%1000:03}"


def build(page, lang):
    cues = json.loads((fixtures / f"{lang}.json").read_text(encoding="utf8"))
    playlist, subs = [], []
    for i, cue in enumerate(cues):
        page.set_content(card(lang, cue, i))
        page.screenshot(path=fixtures / f"{lang}{i}.png")
        start = cue["start"] if i else 0
        end = cues[i+1]["start"] if i < len(cues)-1 else cue["end"] + 1.5
        playlist.append(f"file '{lang}{i}.png'\nduration {end-start:.3f}\n")
        subs.append(f"{i+1}\n{srt(cue['start'])} --> {srt(cue['end'])}\n{cue['text']}\n\n")
    playlist.append(f"file '{lang}6.png'\n")
    script = fixtures / f"{lang}.txt"
    script.write_text("".join(playlist))
    (dest / f"{lang}.srt").write_text("".join(subs).rstrip()+"\n", encoding="utf8", newline="\n")
    shutil.copyfile(fixtures / f"{lang}.asr.json", dest / f"{lang}.asr.json")
    subprocess.run([_binary("ffmpeg"), "-v", "error", "-y", "-f", "concat", "-i", str(script), "-i",
                    str(fixtures / f"{lang}.flac"), "-vf", "fps=25,format=yuv420p", "-c:v", "libx264",
                    "-threads", "4", "-crf", "17", "-g", "50", "-c:a", "aac", "-b:a", "128k",
                    "-shortest", "-movflags", "+faststart", str(dest / f"{lang}.mp4")], check=True)


if __name__ == "__main__":
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(**browser_options())
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        for name in ("en", "zh"):
            build(page, name)
        browser.close()
