"""The browser seam (research R2): detectors and the service only see `RenderedPage`.

`PlaywrightRenderer` is the real implementation; tests use a fake that returns fixture HTML.
"""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class RenderedPage:
    requested_url: str
    final_url: str
    status: int | None
    html: str
    links: tuple[tuple[str, str], ...] = ()  # (href, text), including open shadow roots
    frame_urls: tuple[str, ...] = field(default_factory=tuple)
    screenshot_path: str | None = None


class RenderError(Exception):
    """The page could not be checked (timeout, bot challenge, browser error)."""


class BrowserMissing(Exception):
    """The browser engine is not installed."""


class Renderer(Protocol):
    def render(self, url: str, screenshot_path: str) -> RenderedPage: ...
