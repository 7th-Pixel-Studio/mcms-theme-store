#!/usr/bin/env python3
"""
Take the screenshots of the built previews (after ``build_previews.py``).

Usage::

    pip install playwright && python -m playwright install --with-deps chromium
    python scripts/screenshot_previews.py --output _site

For every ``previews/<identifier>/<version>/index.html`` listed in
``previews/manifest.json``, writes ``desktop.png`` (1280 x 800) and
``phone.png`` (390 x 844) beside it: the top of the first page, as MCMS shows
it in the theme store. Pages are served over HTTP (module scripts do not run
from file:// URLs), with reduced motion so entrance effects are finished.
"""

from __future__ import annotations

import argparse
import functools
import json
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEVICES = {"desktop": (1280, 800), "phone": (390, 844)}


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--output", default="_site", help="The folder build_previews.py wrote.")
    parser.add_argument("--browser", help="A Chrome or Chromium executable (default: Playwright's).")
    parser.add_argument(
        "--allow-failures",
        action="store_true",
        help="Exit without an error when some screenshots fail (the others are kept).",
    )
    options = parser.parse_args(argv)
    root = Path(options.output).resolve()
    listed = json.loads((root / "previews" / "manifest.json").read_text("utf-8"))
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("This script needs Playwright: pip install playwright && python -m playwright install chromium")

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    failures = 0
    try:
        with sync_playwright() as playwright:
            launch = {"executable_path": options.browser} if options.browser else {}
            browser = playwright.chromium.launch(**launch)
            for item in listed:
                folder = f"previews/{item['identifier']}/{item['version']}"
                for device, (width, height) in DEVICES.items():
                    page = browser.new_page(
                        viewport={"width": width, "height": height},
                        device_scale_factor=1,
                        reduced_motion="reduce",
                        is_mobile=device == "phone",
                        has_touch=device == "phone",
                    )
                    errors: list[str] = []
                    page.on("pageerror", lambda error: errors.append(str(error)))  # noqa: B023 (used before the next page)
                    try:
                        response = page.goto(f"{base}/{folder}/index.html", wait_until="networkidle")
                    except Exception as error:  # a page that never settles
                        print(f"error: {folder}: {error}", file=sys.stderr)
                        response = None
                    if response is None or not response.ok:
                        failures += 1
                        print(f"error: {folder}: could not open index.html", file=sys.stderr)
                        page.close()
                        continue
                    page.evaluate("document.fonts.ready")
                    page.wait_for_timeout(300)
                    page.screenshot(path=str(root / folder / f"{device}.png"))
                    page.close()
                    for error in errors:
                        print(f"warning: {folder} ({device}): script error: {error}", file=sys.stderr)
                print(f"{item['identifier']} {item['version']}: screenshots taken")
            browser.close()
    finally:
        server.shutdown()
    return 1 if failures and not options.allow_failures else 0


if __name__ == "__main__":
    sys.exit(main())
