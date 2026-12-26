"""Retake the page's screens for the video, from the real page with its made-up demo companies.

python video/capture.py        needs Google Chrome, and `playwright` in the Python that runs it
"""
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT, SHOTS, PORT = Path(__file__).parents[1], Path(__file__).parent / "shots", 8655
server = subprocess.Popen([sys.executable, "observatory.py", "page", "--demo", "--no-open", "--port", str(PORT)], cwd=ROOT)
try:
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/data/ratings.json", timeout=1)
            break
        except OSError:
            time.sleep(0.25)
    with sync_playwright() as play:
        browser = play.chromium.launch(channel="chrome")
        page = browser.new_context(viewport={"width": 1440, "height": 810}, device_scale_factor=8 / 3,
                                   reduced_motion="reduce", color_scheme="light").new_page()
        page.goto(f"http://127.0.0.1:{PORT}/")
        page.wait_for_selector("h1")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(400)
        box = page.locator("input").first
        for count in range(6):
            box.fill("DEMOA"[:count])
            page.wait_for_timeout(120)
            page.screenshot(path=SHOTS / f"type{count}.jpg", quality=92, type="jpeg")
        page.get_by_role("button", name="Check it").click()
        page.wait_for_timeout(700)
        page.evaluate("document.activeElement.blur(); scrollTo(0, 0)")
        page.screenshot(path=SHOTS / "result.jpg", quality=92, type="jpeg", full_page=True,
                        clip={"x": 0, "y": 0, "width": 1440, "height": 1700})
        browser.close()
finally:
    server.terminate()
