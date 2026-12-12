"""Optional end-to-end test. Requires Python Playwright and Chromium."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def capture(page, name):
    directory = os.environ.get("STUDIO_SCREENSHOTS")
    if directory:
        page.screenshot(path=Path(directory) / (name + ".png"), full_page=True)


def exercise(url, temp):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"), headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: print(msg.text) if msg.type == "error" else None)
        page.set_default_timeout(7000)
        page.goto(url)
        element = page.locator
        click = page.click
        press = page.keyboard.press
        expect(element(".clip")).to_have_count(2)
        expect(element("#monitor")).to_have_js_property("readyState", 4)
        expect(element("#wave path")).to_have_count(1)
        capture(page, "editor")
        click("#play")
        expect(element("#clock")).not_to_have_text("00:00:00")
        click("#play")
        click("#next")
        expect(element("#clock")).to_have_text("00:05:00")
        press("ArrowRight")
        expect(element("#clock")).to_have_text("00:05:01")
        click("#left")
        expect(element(".clip").first).to_contain_text("dusk")
        click("#undo")
        expect(element(".clip").first).to_contain_text("dawn")
        click("#redo")
        expect(element(".clip").first).to_contain_text("dusk")
        click("#undo")
        element("#aspect").select_option("9:16")
        click('[data-look="warm"]')
        element("#focus").focus()
        press("End")
        press("Tab")
        expect(element("#monitor")).to_have_css("object-position", "100% 100%")
        # Upload a local file and explicitly insert it.
        element("#upload").set_input_files(ROOT / "scripts/studio/demo/dawn.mp4")
        expect(element(".asset")).to_have_count(4)
        element(".asset").last.click()
        expect(element(".clip")).to_have_count(3)
        click("#delete")
        expect(element(".clip")).to_have_count(2)
        click("#home")
        element("#end").fill("4")
        press("Enter")
        expect(element("#length")).to_have_text("00:09:00")
        click("#next")
        press("ArrowLeft")
        press("s")
        expect(element(".clip")).to_have_count(3)
        click("#undo")
        click("#home")
        click('[data-tab="captions"]')
        element("#words").fill("A new day")
        click("#addCue")
        expect(element("#cue")).to_have_text("A new day")
        click("#next")
        for _ in range(6):
            press("ArrowLeft")
        press("i")
        for _ in range(24):
            press("ArrowRight")
        press("o")
        click('[data-tab="shorts"]')
        element("#shortName").fill("Into the night")
        click("#addShort")
        expect(element(".short")).to_have_count(1)
        expect(element("#saved")).to_have_text("Saved")
        page.reload()
        click('[data-tab="shorts"]')
        expect(element(".short")).to_contain_text("Into the night")
        click("#duplicate")
        expect(element(".short")).to_contain_text("Review")
        click("#undo")
        element(".short .render").click()
        element("#quality").select_option("draft")
        click("#startJob")
        expect(element("#results video")).to_be_visible(timeout=60000)
        expect(element("#results video")).to_have_js_property("readyState", 4)
        capture(page, "export")
        href = element("#results a[download$='.mp4']").first.get_attribute("href")
        output = temp / "short.mp4"
        output.write_bytes(page.request.get(url + href).body())
        info = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(output)]))
        video, audio = info["streams"]
        assert int(video["nb_frames"]) == 24, video
        assert video["width"] * 16 == video["height"] * 9, video
        assert audio["codec_name"] == "aac"
        press("Escape")
        expect(element("#length")).to_have_text("00:09:00")
        page.set_viewport_size({"width": 390, "height": 844})
        capture(page, "mobile")
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        # Make a concurrent save and confirm a stale browser cannot overwrite it.
        tab = browser.new_page()
        tab.goto(url)
        expect(tab.locator(".clip")).to_have_count(2)
        click("#duplicate")
        expect(element("#saved")).to_have_text("Saved")
        tab.click("#duplicate")
        expect(tab.locator("#saved")).to_contain_text("Conflict")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    assert (ROOT / "scripts/studio/index.html").exists(), "Missing editor entry point"
    from studio import Server
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        with Server(temp / "project") as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                exercise(server.url, temp)
            finally:
                server.shutdown()
                thread.join()
    print("Studio browser workflow passed")
