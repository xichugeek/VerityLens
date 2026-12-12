<img src="frontend/public/logo.svg" width="62" alt="VerityLens">

# VerityLens

[中文](README.md) · [Installation](docs/INSTALL.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md) · [Test report](docs/TEST_REPORT.md)

A local video evidence workbench by XichuGeek. Review interviews, debates and speeches with synchronized captions, measured audio and visual changes, conflicting statements and source records. Click an observation to inspect its original context.

![VerityLens workspace](demo/workspace.png)

## Run

On Windows, install 64-bit Python 3.12, Node.js 22.12+ and Chrome or Edge. Open [Start-VerityLens.cmd](Start-VerityLens.cmd). The launcher provisions a virtual environment, FFmpeg and the frontend on first use. Visit [the local workbench](http://127.0.0.1:8765) and select **EN**.

Alternatively, run `docker compose up -d --build` and open the same address. Run `docker compose down` to stop. Docker uses a separate named volume and has no access to the Windows Colab configuration by default.

1. Drop [en.mp4](demo/en.mp4) and [en.asr.json](demo/en.asr.json) together. The JSON contains actual cloud transcription. The [reference SRT](demo/en.srt) contains the scheduled lines.
2. Opt into World Bank lookups to compare Paris and Lyon against the capital record. Inspect the team size claims and the unsupported award statement. Offline reports keep external claims unresolved.
3. Add [zh.mp4](demo/zh.mp4) and [zh.srt](demo/zh.srt). Compare completed jobs, select a quote, switch to presentation mode or export HTML, PDF and JSON. Linked timestamps require the original job and the same local port.

[Watch the screen capture](demo/walkthrough.mp4) · [Original SVG mark](frontend/public/logo.svg)

## Limits and data handling

- Local jobs use FFmpeg, traditional OpenCV tracking, signal analysis and bilingual text rules. Without a transcript they produce media observations only. Audio groups are tentative. Conflicts need human review. The software makes no assessment of honesty, intent or mental state.
- Separate opt-ins control public country data lookups, audio transcription and landmark processing. Public lookups can reveal the indicator, language and year. Available checks cover current capitals, annual population and nominal GDP in current USD.
- The optional XichuColab bridge sends mono audio for multilingual Whisper transcription or a silent, reduced recording of up to 1,200 frames for MediaPipe. People may remain identifiable. The bridge checks capacity, requests a T4, downloads results and requests shutdown. Check the Colab panel after interruptions.
- GPT-6.3 Astra and a configurable HTTPS Chat Completions adapter receive approved text only. Both require a quote and explicit confirmation. Provider notes are separate from source records. Codex development access, API charges and Colab compute units are separate.
- Private evaluation build. No public project license has been selected. Review [third-party terms](docs/THIRD_PARTY.md) and replace or clear test audio before public distribution. See the [acceptance record](docs/TEST_REPORT.md) for measured results, including the paid API billing failure.
