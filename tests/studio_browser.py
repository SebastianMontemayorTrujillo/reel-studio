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
        executable = shutil.which("chromium")
        chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        if not executable and sys.platform == "darwin" and chrome.is_file():
            executable = str(chrome)
        browser = pw.chromium.launch(executable_path=executable, headless=True)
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
        # Both the ruler and the grab handles map pixels onto edited frames.
        box = element("#ruler").bounding_box()
        page.mouse.click(box["x"] + .75 * box["width"], box["y"] + 15)
        expect(element("#clock")).to_have_text("00:07:15")
        click("#home")
        edge = element(".clip .end").first.bounding_box()
        x, y = edge["x"] + 2, edge["y"] + 10
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x - box["width"] * .1, y, steps=5)
        page.mouse.up()
        expect(element("#length")).to_have_text("00:09:00")
        click("#undo")
        expect(element("#length")).to_have_text("00:10:00")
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
        element("#srt").set_input_files({
            "name": "example.srt", "mimeType": "text/plain",
            "buffer": b"1\n00:00:03,000 --> 00:00:04,500\nAcross the cut\n"
        })
        expect(element(".caption")).to_have_count(2)
        bulk = "\n\n".join(
            f"{i}\n00:00:05,000 --> 00:00:06,000\nLine {i}" for i in range(1, 41))
        element("#srt").set_input_files({
            "name": "bulk.srt", "mimeType": "text/plain", "buffer": bulk.encode()})
        expect(element(".caption")).to_have_count(40)
        element("#pager button").last.click()
        expect(element(".caption")).to_have_count(2)
        element(".caption textarea").last.fill("Last line")
        press("Tab")
        expect(element(".caption textarea").last).to_have_value("Last line")
        click("#undo")
        click("#undo")
        element("#search").fill("across")
        expect(element(".caption")).to_have_count(1)
        element(".caption .row button").first.click()
        expect(element("#clock")).to_have_text("00:03:00")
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
        plan_url = element("#results a[download='plan.json']").get_attribute("href")
        plan = page.request.get(url + plan_url).json()
        assert plan["range_frames"] == [114, 138], plan
        assert Path(plan["captions"]).read_text().count("-->") == 2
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
        element("#results video").focus()
        press("Space")
        expect(element("#results video")).to_have_js_property("ended", True)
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
