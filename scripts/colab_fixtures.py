"""Cloud-only bilingual speech benchmark. Run alongside colab_asr.py in /content."""
from pathlib import Path
import json
import subprocess
import sys
import zipfile

from colab_asr import load_model, transcribe

model = load_model()
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "gTTS", "pydub"])
from gtts import gTTS
from pydub import AudioSegment

lines = {
    "en": ["Paris is the capital of France.", "The team has twelve members.",
           "The team has twenty members.", "Our project won an award.",
           "I think the design is beautiful.", "It might rain tomorrow.",
           "Lyon is the capital of France."],
    "zh": ["法国的首都是巴黎。", "团队有十二名成员。", "团队有二十名成员。",
           "我们的项目获得了一个奖项。", "我觉得这个设计很漂亮。", "明天可能会下雨。",
           "法国的首都是里昂。"],
}
root = Path("/content/samples")
root.mkdir(exist_ok=True)
for lang, phrases in lines.items():
    track = AudioSegment.silent(900, frame_rate=24000)
    cues = []
    for i, text in enumerate(phrases):
        gTTS(text, lang="zh-CN" if lang == "zh" else "en", timeout=8).save("line.mp3")
        piece = AudioSegment.from_mp3("line.mp3")
        start = len(track)
        track += piece
        cues.append(dict(start=start/1000, end=len(track)/1000, text=text))
        track += AudioSegment.silent(1150, frame_rate=24000)
    print(lang, "gTTS", len(track))
    audio = root / (lang + ".flac")
    track.export(audio, format="flac")
    (root / (lang + ".json")).write_text(json.dumps(cues, ensure_ascii=False, indent=2))
    transcribe(model, audio, root / (lang + ".asr.json"))
with zipfile.ZipFile("/content/samples.zip", "w") as z:
    for path in root.iterdir():
        z.write(path, path.name)
