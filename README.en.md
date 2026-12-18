<img src="frontend/public/logo.svg" width="62" alt="VerityLens">

# VerityLens (v0.2.0)

[中文](README.md) · [Installation](docs/INSTALL.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md) · [Test report](docs/TEST_REPORT.md) · [MIT License](LICENSE)

**VerityLens** is an open-source, local-first **multimodal video evidence and claim-verification workbench** by XichuGeek. Drop in interviews, keynotes, or debates—or paste a public HTTPS video URL—to inspect synchronized captions, forward-looking predictions, numeric conflicts, open-domain public reference checks, acoustic pitch/loudness shifts, and visual/gesture kinematics along a multi-track timeline. Click any evidence item to jump straight back to its exact video frame and export timestamped HTML, PDF, or JSON reports.

![VerityLens workspace](demo/workspace.png)

## Highlights (v0.2.0)

- **Two Easy Import Modes**: Paste a public HTTPS video URL (`yt-dlp` pulls video + captions automatically with optional clip duration) OR drag-and-drop local MP4/MOV/WebM/MKV + `.srt`/`.vtt`/Whisper `.json`.
- **Cross-Modal Review Focus**: Aligns spoken claims with acoustic delivery (loudness, pitch semitone shift, speech rate) and visual kinematics (OpenCV tracking or optional MediaPipe face/pose landmarks) to surface high-priority review moments.
- **Fact & Consistency Verification**: Detects intra-video and cross-video numerical/entity conflicts offline, plus opt-in World Bank (capitals, population, nominal GDP) and Wikipedia open-domain context checks with prediction/quantitative tagging.
- **Traceable Reports**: Export HTML, PDF, and JSON with clickable deep links back to the local workbench timestamp.
- **Local-First & Privacy-Bounded**: Binds strictly to `127.0.0.1` with CSP, cross-site blocking, and SSRF private-IP protection.

## Quick Start

### Option 1: Prebuilt Windows Release ZIP (No Node.js Required)
1. Download and extract `VerityLens-v0.2.0-win.zip` from GitHub Releases.
2. Install 64-bit **Python 3.12** (3.11–3.13 supported; check *Add python.exe to PATH*) and Chrome or Edge.
3. Double-click [Start-VerityLens.cmd](Start-VerityLens.cmd). The launcher creates an isolated `.venv`, installs pinned Python packages (including `yt-dlp`), fetches verified FFmpeg 9.1, uses the bundled prebuilt `frontend/dist`, and opens [http://127.0.0.1:8765](http://127.0.0.1:8765).

### Option 2: From Source / Docker Compose
- **From source on Windows**: Install Python 3.12 and Node.js 22.12+, then run `Start-VerityLens.cmd`.
- **Docker Compose**: Run `docker compose up -d --build` and open [http://127.0.0.1:8765](http://127.0.0.1:8765).

## Scientific Boundaries & License

- All acoustic and visual signals are **objective review markers** only. They never estimate deception, truthfulness, intent, or emotional state, and VerityLens never outputs a "lie detector score."
- Separate opt-ins govern public API lookups (World Bank / Wikipedia), optional cloud GPU transcription & MediaPipe landmarks (via XichuColab MCP), and optional paid LLM review notes.
- Released under the [MIT License](LICENSE). See [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md) for third-party dependency notices and [docs/TEST_REPORT.md](docs/TEST_REPORT.md) for verification details.
