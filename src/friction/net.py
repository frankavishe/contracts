"""Shared HTTP helpers: polite pacing and retry with backoff (Constitution I)."""

import time
from collections.abc import Callable

import httpx

USER_AGENT = "friction-lead-scraper/0.1"
RETRY_STATUSES = {429, 500, 502, 503, 504}


def make_client(**kwargs) -> httpx.Client:
    headers = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    return httpx.Client(headers=headers, timeout=kwargs.pop("timeout", 30.0), **kwargs)


class Pacer:
    """Enforces a minimum interval between successive calls."""

    def __init__(self, min_interval: float, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self.min_interval = min_interval
        self._sleep = sleep
        self._clock = clock
        self._last: float | None = None

    def wait(self) -> None:
        now = self._clock()
        if self._last is not None:
            remaining = self.min_interval - (now - self._last)
            if remaining > 0:
                self._sleep(remaining)
        self._last = self._clock()


def request_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    pacer: Pacer | None = None,
    max_attempts: int = 4,
    sleep: Callable[[float], None] = time.sleep,
    **kwargs,
) -> httpx.Response:
    """Send a request, retrying 429/5xx and transport errors with exponential backoff."""
    for attempt in range(1, max_attempts + 1):
        if pacer:
            pacer.wait()
        try:
            resp = client.request(method, url, **kwargs)
        except httpx.TransportError:
            if attempt == max_attempts:
                raise
            sleep(2 ** (attempt - 1))
            continue
        if resp.status_code not in RETRY_STATUSES or attempt == max_attempts:
            return resp
        delay = float(2 ** (attempt - 1))
        retry_after = resp.headers.get("Retry-After")
        if retry_after and retry_after.isdigit():
            delay = max(delay, float(retry_after))
        sleep(delay)
    raise AssertionError("unreachable")
