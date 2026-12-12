"""Run against an isolated instance. Delete only the synthetic job created here."""
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def run(url):
    with httpx.Client(base_url=url, timeout=100) as c:
        for _ in range(60):
            try:
                if c.get("/api/health").is_success:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(1)
        assert c.get("/").is_success
        files = dict(file=("test.mp4", (ROOT / "demo/zh.mp4").read_bytes()),
                     subtitles=("test.srt", (ROOT / "demo/zh.srt").read_bytes()))
        r = c.post("/api/jobs", files=files).raise_for_status()
        job = "/api/jobs/" + r.json()["id"]
        try:
            for _ in range(120):
                d = c.get(job).json()
                if d["status"] in ("completed", "failed"):
                    break
                time.sleep(.5)
            assert d["status"] == "completed", d
            report = c.get(job + "/report").raise_for_status().json()
            assert len(report["conflicts"]) == 2 and len(report["claims"]) == 7
            assert all(x["status"] == "insufficient" for x in report["checks"])
            print("Video", report["duration"], "s", len(report["media"]["frames"]), "frames")
            seek = c.get(job + "/files/preview.mp4", headers={"Range": "bytes=0-99"})
            assert seek.status_code == 206 and len(seek.content) == 100
            for kind in ["json", "html", "pdf"]:
                response = c.get(job + "/export/" + kind).raise_for_status()
                assert len(response.content) > 500
                print(kind, len(response.content), "bytes")
                if kind == "pdf":
                    assert response.content.startswith(b"%PDF")
                    from pypdf import PdfReader
                    import io
                    text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages)
                    assert "巴黎" in text
            print("PASS")
        finally:
            c.delete(job).raise_for_status()


if __name__ == "__main__":
    run(sys.argv[1])
