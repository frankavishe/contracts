"""Headless Chromium renderer (research R1, R3–R6). The only module that imports playwright.

Not unit-tested (Constitution V forbids live browsers in tests); covered by the quickstart smoke
run. Everything it returns goes through the same `RenderedPage` the fake renderer produces.
"""

import time
from typing import Self

from friction.dom.render import BrowserMissing, RenderedPage, RenderError
from friction.net import USER_AGENT

NETWORK_IDLE_CAP_MS = 5_000
# Interstitial challenge pages. Not "challenge-platform": Cloudflare injects that script on
# ordinary pages too.
CHALLENGE_TITLES = ("just a moment", "checking your browser", "attention required")
CHALLENGE_HTML = ('id="challenge-form"', "cf-challenge-running")

# Collect (href, text) for a[href] and [data-href], walking open shadow roots.
_LINKS_JS = """
() => {
  const out = [];
  const walk = (root) => {
    root.querySelectorAll('a[href], [data-href]').forEach((el) => {
      const href = el.getAttribute('href') || el.getAttribute('data-href') || '';
      out.push([href, (el.innerText || el.textContent || '').trim().slice(0, 200)]);
    });
    root.querySelectorAll('*').forEach((el) => { if (el.shadowRoot) walk(el.shadowRoot); });
  };
  walk(document);
  return out;
}
"""


class PlaywrightRenderer:
    """Context manager: launches Chromium once; each render uses a fresh browser context."""

    def __init__(self, timeout_s: float = 20.0):
        self.timeout_ms = int(timeout_s * 1000)
        self._pw = None
        self._browser = None

    def __enter__(self) -> Self:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(headless=True)
        except PlaywrightError as exc:
            self._pw.stop()
            if "Executable doesn't exist" in str(exc) or "playwright install" in str(exc):
                raise BrowserMissing(str(exc).splitlines()[0]) from exc
            raise
        return self

    def __exit__(self, *exc) -> None:
        if self._browser is not None:
            self._browser.close()
        if self._pw is not None:
            self._pw.stop()

    def render(self, url: str, screenshot_path: str) -> RenderedPage:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeout

        if self._browser is None:
            raise RuntimeError("PlaywrightRenderer must be used as a context manager")
        context = self._browser.new_context(
            user_agent=USER_AGENT, viewport={"width": 390, "height": 844},
            device_scale_factor=2, is_mobile=True, has_touch=True, accept_downloads=False)
        try:
            page = context.new_page()
            started = time.monotonic()
            try:
                response = page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
            except PlaywrightTimeout as exc:
                raise RenderError(f"timeout after {self.timeout_ms // 1000}s") from exc
            except PlaywrightError as exc:
                raise RenderError(str(exc).splitlines()[0][:200]) from exc
            remaining = self.timeout_ms - int((time.monotonic() - started) * 1000)
            try:  # widgets inject late; many pages never go network-idle (R4)
                page.wait_for_load_state("networkidle",
                                         timeout=max(1, min(NETWORK_IDLE_CAP_MS, remaining)))
            except PlaywrightTimeout:
                pass
            try:
                html = page.content()
                title = page.title().lower()
                links = tuple((str(h).strip(), " ".join(str(t).split()))
                              for h, t in page.evaluate(_LINKS_JS))
                frame_urls = tuple(f.url for f in page.frames if f.url and f.url != "about:blank")
            except PlaywrightError as exc:
                raise RenderError(str(exc).splitlines()[0][:200]) from exc
            low = html.lower()
            if any(m in title for m in CHALLENGE_TITLES) or any(m in low for m in CHALLENGE_HTML):
                raise RenderError("bot challenge")
            shot: str | None = screenshot_path
            try:
                page.screenshot(path=screenshot_path, full_page=False)
            except PlaywrightError:
                shot = None
            return RenderedPage(
                requested_url=url, final_url=page.url,
                status=response.status if response is not None else None,
                html=html, links=links, frame_urls=frame_urls, screenshot_path=shot)
        finally:
            context.close()
