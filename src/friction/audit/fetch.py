"""Fetch a business home page: the stored address plus an http:// probe (research R2)."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

import httpx

from friction.audit.robots import RobotsChecker
from friction.net import Pacer, request_with_retry

MAX_BYTES = 1_000_000
SSL_MARKERS = ("certificate", "ssl", "tls")


@dataclass
class SiteSnapshot:
    requested_url: str
    final_url: str | None = None
    status: int | None = None  # status of the response used for content checks
    html: str | None = None  # set only for 2xx HTML responses
    ssl_error: str | None = None
    error: str | None = None  # non-SSL transport error on the main request
    http_probe_url: str | None = None
    http_final_url: str | None = None  # where the http:// variant ended up, if it answered
    http_redirects_to_https: bool | None = None  # None = unknown (probe failed)
    blocked_by_robots: bool = False

    @property
    def reachable(self) -> bool:
        return self.status is not None and self.status < 400


def normalize_url(raw: str) -> str:
    raw = raw.strip()
    if "://" not in raw:
        raw = "https://" + raw
    parts = urlsplit(raw)
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/",
                       parts.query, ""))


def is_ssl_error(exc: Exception) -> bool:
    return isinstance(exc, httpx.ConnectError) and any(
        m in str(exc).lower() for m in SSL_MARKERS)


def fetch_site(client: httpx.Client, url: str, robots: RobotsChecker | None = None,
               pacer: Pacer | None = None,
               sleep: Callable[[float], None] = time.sleep) -> SiteSnapshot:
    url = normalize_url(url)
    snap = SiteSnapshot(requested_url=url)
    if robots is not None and not robots.allowed(url):
        snap.blocked_by_robots = True
        return snap

    def get(u: str) -> httpx.Response:
        return request_with_retry(client, "GET", u, pacer=pacer, max_attempts=2, sleep=sleep,
                                  follow_redirects=True)

    main: httpx.Response | None = None
    try:
        main = get(url)
    except httpx.TransportError as exc:
        if is_ssl_error(exc):
            snap.ssl_error = _short(exc)
        else:
            snap.error = _short(exc)

    probe: httpx.Response | None = None
    if url.startswith("https://"):
        snap.http_probe_url = "http://" + url.removeprefix("https://")
        try:
            probe = get(snap.http_probe_url)
            snap.http_final_url = str(probe.url)
            snap.http_redirects_to_https = probe.url.scheme == "https"
        except httpx.TransportError as exc:
            if is_ssl_error(exc):  # it did redirect to https, which then failed
                snap.http_redirects_to_https = True
    elif main is not None:
        snap.http_probe_url = url
        snap.http_final_url = str(main.url)
        snap.http_redirects_to_https = main.url.scheme == "https"

    content = main if main is not None else probe
    if content is not None:
        snap.final_url = str(content.url)
        snap.status = content.status_code
        ctype = content.headers.get("content-type", "").lower()
        if content.status_code < 300 and ("html" in ctype or not ctype):
            snap.html = content.content[:MAX_BYTES].decode(content.encoding or "utf-8",
                                                           errors="replace")
    return snap


def _short(exc: Exception) -> str:
    return (str(exc) or type(exc).__name__)[:300]
