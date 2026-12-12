"""Real-browser acceptance test. Isolated data, no inference or paid requests."""
import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright, expect

from backend.exports import browser_options
from backend.media import _binary

root = Path(__file__).resolve().parents[1]
out = root / "output/playwright"
out.mkdir(parents=True, exist_ok=True)


@contextmanager
def server():
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        proc = subprocess.Popen([sys.executable, "-m", "backend.serve", "--port", str(port)],
                                env={**os.environ, "VERITY_DATA": tmp}, cwd=root)
        try:
            with httpx.Client(base_url=url) as client:
                for _ in range(100):
                    try:
                        if client.get("/api/health").is_success:
                            break
                    except httpx.HTTPError:
                        time.sleep(.15)
                else:
                    raise RuntimeError("Service did not start")
            yield url
        finally:
            proc.terminate()
            proc.wait(timeout=20)


def exercise(runtime, url, online, record):
    browser = runtime.chromium.launch(**browser_options())
    size = {"width": 1600, "height": 900}
    options = dict(record_video_dir=str(out), record_video_size=size) if record else {}
    context = browser.new_context(viewport=size, accept_downloads=True, **options)
    page = context.new_page()
    page.set_default_timeout(25000)
    tid = page.get_by_test_id
    errors, result = [], {"browser": browser.version, "online": online, "uploads": []}
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)

    def linger(ms=850):
        if record:
            page.wait_for_timeout(ms)

    def screenshot(name):
        page.screenshot(path=out / (name + ".png"))

    def until(predicate):
        deadline = time.monotonic() + 8
        while not page.evaluate(predicate):
            if time.monotonic() > deadline:
                raise AssertionError(predicate)
            page.wait_for_timeout(80)

    def upload(lang, extension):
        tid("video-file").set_input_files(root / f"demo/{lang}.mp4")
        tid("project-name").fill("双语核查")
        tid("subtitle-file").set_input_files(root / f"demo/{lang}.{extension}")
        if online:
            tid("online").check()
        linger()
        start = time.monotonic()
        with page.expect_response(lambda r: r.url.endswith("/api/jobs") and r.request.method == "POST") as event:
            tid("start-analysis").click()
        assert event.value.ok, event.value.status
        job = event.value.json()["id"]
        expect(tid("job-" + job)).to_be_visible()
        expect(tid("nav-report")).to_be_visible()
        expect(page.locator(".conflict-link")).to_be_visible(timeout=90000)
        job_url = url + "/api/jobs/" + job
        d = page.request.get(job_url + "/report").json()
        assert d["status"] == "completed" and len(d["conflicts"]) == 2
        assert len(d["claims"]) == 7 and len(d["media"]["waveform"]) > 10
        checks = [c["status"] for c in d["checks"]]
        if online:
            assert checks.count("supported") == 1 and checks.count("contradicted") == 1
            assert checks.count("insufficient") == 3
        else:
            assert all(s == "insufficient" for s in checks)
        result["uploads"].append(dict(language=lang, duration=d["duration"], seconds=round(time.monotonic()-start, 2),
                                      conflicts=len(d["conflicts"]), claims=len(d["claims"]), checks=checks))
        return job

    try:
        page.goto(url)
        expect(tid("import-video")).to_be_visible()
        screenshot("empty")
        linger()
        en = upload("en", "asr.json")
        tid("language").click()
        expect(tid("nav-report")).to_have_text("Report")
        tid("tab-cues").click()
        page.locator("button.quote").nth(2).click()
        linger()
        tid("language").click()
        zh = upload("zh", "srt")
        tid("tab-claims").click()
        page.locator("button.quote").nth(2).click()
        expect(tid("onscreen-cue")).to_contain_text("二十")
        delta = abs(tid("player").evaluate("v=>v.currentTime") - 8.96)
        assert delta < .05
        result["seek_error_s"] = round(delta, 4)
        screenshot("workspace")
        tid("play").click()
        until("document.querySelector('video').currentTime>9.5")
        result["playback"] = page.evaluate("""async () => {
            const samples = []
            let last = performance.now()
            const video = document.querySelector('video')
            while (samples.length < 60) {
                const now = await new Promise(resolve => requestAnimationFrame(resolve))
                samples.push(now-last)
                last = now
            }
            const q = video.getVideoPlaybackQuality()
            samples.sort((a,b) => a-b)
            return {raf_p95_ms: +samples[56].toFixed(2), stalls_over_100_ms: samples.filter(x=>x>100).length,
                    video_frames:q.totalVideoFrames, dropped_frames:q.droppedVideoFrames}
        }""")
        linger()
        tid("play").click()
        tid("tab-events").click()
        linger()
        tid("tab-checks").click()
        if online:
            expect(page.locator('a[href^="https://api.worldbank.org/"]').first).to_be_visible()
        linger()
        tid("nav-report").click()
        expect(tid("export-html")).to_be_visible()
        screenshot("report")
        linger()
        for kind in ("json", "html", "pdf"):
            with page.expect_download(timeout=45000) as event:
                tid("export-"+kind).click()
            path = out / ("report."+kind)
            event.value.save_as(path)
            assert path.stat().st_size > 500
            if kind == "pdf":
                assert path.read_bytes().startswith(b"%PDF-")
        result["downloads"] = ["html", "pdf", "json"]
        if not record:
            offline = context.new_page()
            offline.goto((out / "report.html").as_uri())
            with context.expect_page() as child:
                offline.locator("a").filter(has_text="00:00:08.960").first.click()
            linked = child.value
            expect(linked.get_by_test_id("onscreen-cue")).to_contain_text("二十")
            result["export_link"] = True
            linked.close()
            offline.close()
            page.bring_to_front()
        tid("nav-compare").click()
        for job in [en, zh]:
            tid("compare-" + job).check()
        tid("run-compare").click()
        expect(tid("comparison-results")).to_be_visible()
        screenshot("compare")
        rows = tid("comparison-results").locator("button.quote")
        assert rows.count() >= 2
        result["comparison_links"] = rows.count()
        linger(1250)
        rows.first.click()
        expect(tid("player")).to_be_visible()
        linger()
        tid("presentation").click()
        expect(tid("expand-library")).to_be_visible()
        screenshot("presentation")
        linger()
        page.keyboard.press("Escape")
        page.keyboard.press("f")
        until("!!document.fullscreenElement")
        linger()
        page.keyboard.press("f")
        until("!document.fullscreenElement")
        result["fullscreen"] = True
        if not record:
            cdp = context.new_cdp_session(page)

            def snapshot():
                cdp.send("HeapProfiler.collectGarbage")
                return {**cdp.send("Memory.getDOMCounters"),
                        "heap_mib": round(cdp.send("Runtime.getHeapUsage")["usedSize"]/1048576, 2)}
            measurements = [snapshot()]
            for i in range(24):
                tid("nav-report").click()
                expect(tid("export-pdf")).to_be_visible()
                tid("nav-workspace").click()
                expect(tid("player")).to_be_visible()
                if i % 8 == 7:
                    page.wait_for_timeout(350)
                    measurements.append(snapshot())
            result["gc_samples"] = measurements
            page.set_viewport_size({"width": 390, "height": 844})
            expect(tid("player")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            screenshot("mobile")
        result["errors"] = errors
        assert not errors, errors[:4]
        print(json.dumps(result, ensure_ascii=False, indent=2))
        (out / ("recording.json" if record else "results.json")).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    except Exception:
        screenshot("failure")
        print(page.locator("body").inner_text()[:1200], errors[:4])
        raise
    finally:
        context.close()
        browser.close()
    if record:
        subprocess.run([_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-i", str(page.video.path()),
                        "-threads", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags",
                        "+faststart", str(root / "demo/walkthrough.mp4")], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--online", action="store_true", help="Allow World Bank aggregate lookups")
    parser.add_argument("--record", action="store_true", help="Record this session as a silent screen capture")
    args = parser.parse_args()
    with server() as url, sync_playwright() as runtime:
        exercise(runtime, url, args.online, args.record)
