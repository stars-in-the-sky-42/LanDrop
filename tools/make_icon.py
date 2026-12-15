"""Render the app icon with the locally installed Chrome and pack a PNG-based ICO.

Development-only helper. Run with the workspace virtual environment:
    .venv\\Scripts\\python.exe tools\\make_icon.py
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "web" / "assets"

SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="256" height="256">
  <rect x="2" y="2" width="60" height="60" rx="17" fill="#1b1a17"/>
  <path d="M15 26a23 23 0 0 1 34 0" fill="none" stroke="#fffdf8" stroke-width="5.5" stroke-linecap="round"/>
  <path d="M24 35a11 11 0 0 1 16 0" fill="none" stroke="#c7ef63" stroke-width="5.5" stroke-linecap="round"/>
  <circle cx="32" cy="43" r="3.7" fill="#ff5b35"/>
</svg>
"""


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    png_path = ASSETS / "icon.png"
    ico_path = ASSETS / "icon.ico"
    html = (
        "<!doctype html><html><head><style>"
        "html,body{margin:0;width:256px;height:256px;background:transparent;overflow:hidden}"
        "svg{display:block}"
        "</style></head><body>" + SVG + "</body></html>"
    )
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 256, "height": 256})
        page.set_content(html)
        page.screenshot(path=str(png_path), omit_background=True)
        browser.close()

    png = png_path.read_bytes()
    # ICO container with one 256x256 entry that embeds a PNG (supported since
    # Windows Vista). Width/height 0 means 256 in the ICO directory.
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png), 22)
    ico_path.write_bytes(header + entry + png)
    print(f"Wrote {png_path} and {ico_path} ({len(png)} byte PNG)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
