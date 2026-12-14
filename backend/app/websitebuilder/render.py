"""Render a mockup in headless Chromium and capture what it actually looks like.

Mockups are often not plain markup. A Claude Design export or a prototype tool's HTML
may be a script that builds the page at load time, so its source says little about
the design. Rendering it gives the finished DOM, with scripts run and fonts loaded,
plus a full-page screenshot. That is what the model implements from.

Every step is optional: with no Chromium on the machine, the caller carries on from
the raw source alone.
"""
from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass

log = logging.getLogger(__name__)

VIEWPORT = {"width": 1440, "height": 900}
MAX_SCREENSHOT_HEIGHT = 6000
NAV_TIMEOUT_MS = 30_000

# Returned from the page: the DOM of the frame that holds the design. Share pages often
# wrap the design in an iframe from another origin. The frame with the most visible
# elements is the design; the wrapper is a few buttons around it.
_COUNT_JS = "() => document.body ? document.body.querySelectorAll('*').length : 0"


@dataclass
class Rendered:
    html: str
    screenshot: bytes | None
    title: str
    final_url: str


class RenderUnavailable(RuntimeError):
    pass


NO_BROWSER = "No Chromium-based browser was found. Installing Microsoft Edge or Google Chrome fixes this."


def render(url: str, *, wait_ms: int = 2500) -> Rendered:
    """Open `url` (https:// or file://) and return the design frame's DOM + screenshot."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as err:  # noqa: BLE001
        raise RenderUnavailable(f"Playwright is not available: {err}") from err

    from ..services import chromium_launch

    with tempfile.TemporaryDirectory(prefix="wb-chromium-") as profile, sync_playwright() as pw:
        try:
            ctx = chromium_launch.launch_persistent_context(
                pw, user_data_dir=profile, headless=True, viewport=VIEWPORT, device_scale_factor=1,
            )
        except chromium_launch.NoChromiumAvailable as err:
            raise RenderUnavailable(NO_BROWSER) from err
        try:
            page = ctx.new_page()
            page.goto(url, wait_until="load", timeout=NAV_TIMEOUT_MS)
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:  # noqa: BLE001 — pages with live connections never go idle
                pass
            page.wait_for_timeout(wait_ms)

            best, best_count = page.main_frame, -1
            for frame in page.frames:
                try:
                    count = frame.evaluate(_COUNT_JS)
                except Exception:  # noqa: BLE001 — detached or cross-process frame
                    continue
                if count > best_count:
                    best, best_count = frame, count
            html = best.content()

            shot = None
            target = page
            if best is not page.main_frame:
                # Screenshot the iframe element itself, not the share page chrome around it.
                el = best.frame_element()
                if el:
                    target = el
            try:
                if target is page:
                    height = page.evaluate("() => document.documentElement.scrollHeight") or VIEWPORT["height"]
                    page.set_viewport_size({"width": VIEWPORT["width"], "height": min(int(height), MAX_SCREENSHOT_HEIGHT)})
                    shot = page.screenshot(full_page=False, type="png")
                else:
                    shot = target.screenshot(type="png")
            except Exception as err:  # noqa: BLE001
                log.info("screenshot failed: %s", err)
            return Rendered(html=html, screenshot=shot, title=page.title(), final_url=page.url)
        finally:
            ctx.close()
