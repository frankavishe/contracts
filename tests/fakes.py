"""Test doubles: no browser is launched and no mail is sent (Constitution V)."""

from email.message import EmailMessage
from html.parser import HTMLParser
from pathlib import Path

from friction.config import Settings
from friction.dom.render import RenderedPage


class FakeSender:
    """Records messages instead of sending; raises `fail` when it is set."""

    def __init__(self, fail: Exception | None = None):
        self.fail = fail
        self.sent: list[EmailMessage] = []

    def send(self, msg: EmailMessage) -> None:
        if self.fail is not None:
            raise self.fail
        self.sent.append(msg)


def smtp_settings(tmp_path=None, **overrides) -> Settings:
    """Complete SMTP settings for a (never contacted) local test server."""
    values = {"SMTP_HOST": "localhost", "SMTP_PORT": 1025, "SMTP_SECURITY": "none",
              "SMTP_FROM": "me@example.com", "SMTP_FROM_NAME": "Me"}
    if tmp_path is not None:
        values["FRICTION_SCREENSHOT_DIR"] = str(tmp_path / "screenshots")
    values.update(overrides)
    return Settings(_env_file=None, **values)


class _Extract(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: list[list[str]] = []
        self.frames: list[str] = []
        self._open: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "iframe" and a.get("src"):
            self.frames.append(a["src"])
        href = a.get("href") if tag == "a" else None
        href = href or a.get("data-href")
        if href:
            self._open = [href, ""]
            self.links.append(self._open)

    def handle_endtag(self, tag):
        self._open = None

    def handle_data(self, data):
        if self._open is not None:
            self._open[1] += data


class FakeRenderer:
    """Maps URL -> fixture HTML (str) or an Exception to raise."""

    def __init__(self, pages: dict[str, str | Exception], *, screenshot_fails: bool = False,
                 final_urls: dict[str, str] | None = None):
        self.pages = pages
        self.screenshot_fails = screenshot_fails
        self.final_urls = final_urls or {}
        self.calls: list[str] = []

    def render(self, url: str, screenshot_path: str) -> RenderedPage:
        self.calls.append(url)
        result = self.pages[url]
        if isinstance(result, Exception):
            raise result
        p = _Extract()
        p.feed(result)
        shot = None
        if not self.screenshot_fails:
            Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
            Path(screenshot_path).write_bytes(b"PNG")
            shot = screenshot_path
        return RenderedPage(
            requested_url=url, final_url=self.final_urls.get(url, url), status=200, html=result,
            links=tuple((h.strip(), " ".join(t.split())) for h, t in p.links),
            frame_urls=tuple(p.frames), screenshot_path=shot)


# --- phase 9: inbox intake --------------------------------------------------------------------

INBOX_FIXTURES = Path(__file__).parent / "fixtures" / "inbox"


class FakeMailbox:
    """Yields the given raw messages; raises `fail` after `fail_after` messages (or at once)."""

    def __init__(self, messages: list[bytes], fail: Exception | None = None,
                 fail_after: int | None = None):
        self.items = list(messages)
        self.fail = fail
        self.fail_after = fail_after
        self.calls: list[tuple] = []

    def messages(self, since, limit):
        self.calls.append((since, limit))
        if self.fail is not None and self.fail_after is None:
            raise self.fail
        for i, raw in enumerate(self.items[:limit]):
            if self.fail is not None and i == self.fail_after:
                raise self.fail
            yield raw
        if self.fail is not None and self.fail_after is not None \
                and self.fail_after >= len(self.items[:limit]):
            raise self.fail


def imap_settings(tmp_path=None, **overrides) -> Settings:
    """`smtp_settings` plus complete IMAP settings for a (never contacted) server."""
    values = {"IMAP_HOST": "localhost", "IMAP_USER": "me@example.com",
              "IMAP_PASSWORD": "s3cret-imap"}
    values.update(overrides)
    return smtp_settings(tmp_path, **values)


def load_eml(name: str) -> bytes:
    return (INBOX_FIXTURES / name).read_bytes()
