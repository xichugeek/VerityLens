"""Execute only inside a Google Colab CUDA runtime via XichuColab."""
import json
import os
import subprocess
import sys
from pathlib import Path


def load_model():
    if not Path("/content").is_dir() or not os.environ.get("COLAB_RELEASE_TAG"):
        raise RuntimeError("Google Colab only")
    subprocess.run(["nvidia-smi", "-L"], check=True)
    import ctypes
    import site
    try:
        ctypes.CDLL("libcublas.so.12")
        ctypes.CDLL("libcudnn.so.9")
    except OSError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                               "nvidia-cublas-cu12", "nvidia-cudnn-cu12==9.10.2.21"])
        for lib in ("libcublasLt.so.12", "libcublas.so.12", "libcudnn.so.9"):
            path = next(path for base in site.getsitepackages()
                        for path in Path(base).glob("nvidia/*/lib/" + lib))
            ctypes.CDLL(str(path), mode=ctypes.RTLD_GLOBAL)
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                           "faster-whisper>=1.2,<2"])
    from faster_whisper import WhisperModel
    return WhisperModel("large-v3-turbo", device="cuda", compute_type="float16")


def transcribe(model, audio, target):
    import numpy as np
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(audio), "-vn", "-ar",
                                   "16000", "-ac", "1", "-f", "f32le", "-"])
    segments, info = model.transcribe(np.frombuffer(pcm, dtype="<f4").copy(), beam_size=5, vad_filter=True,
                                      word_timestamps=True, condition_on_previous_text=False,
                                      vad_parameters=dict(min_silence_duration_ms=500))
    cues = []
    for segment in segments:
        words = segment.words or []
        if segment.text.strip():
            cues.append(dict(start=round(words[0].start if words else segment.start, 3),
                             end=round(words[-1].end if words else segment.end, 3),
                             text=segment.text.strip(), language=info.language,
                             words=[dict(start=w.start, end=w.end, text=w.word) for w in words]))
    Path(target).write_text(json.dumps(cues, ensure_ascii=False), encoding="utf-8")
    print("Language", info.language, "segments", len(cues))


if __name__ == "__main__":
    transcribe(load_model(), "/content/audio.flac", "/content/transcript.json")
