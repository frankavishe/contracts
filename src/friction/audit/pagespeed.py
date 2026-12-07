"""Google PageSpeed Insights v5 client (mobile performance)."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote

import httpx

from friction.net import Pacer, request_with_retry

PSI_URL = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
PSI_TIMEOUT = 120.0


class PageSpeedError(RuntimeError):
    """Raised when PageSpeed Insights returns a non-success response."""


@dataclass
class PageSpeedResult:
    url: str
    score: int | None  # 0-100
    lcp_ms: float | None
    fcp_ms: float | None
    report_url: str  # public report link; never contains the API key


def report_url(url: str, strategy: str = "mobile") -> str:
    return f"https://pagespeed.web.dev/analysis?url={quote(url, safe='')}&form_factor={strategy}"


class PageSpeedClient:
    def __init__(self, client: httpx.Client, api_key: str, pacer: Pacer | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self._client = client
        self._api_key = api_key
        self._pacer = pacer
        self._sleep = sleep

    def run(self, url: str, strategy: str = "mobile") -> PageSpeedResult:
        params = {"url": url, "strategy": strategy, "category": "performance",
                  "key": self._api_key}
        try:
            resp = request_with_retry(self._client, "GET", PSI_URL, pacer=self._pacer,
                                      max_attempts=2, sleep=self._sleep, params=params,
                                      timeout=PSI_TIMEOUT)
        except httpx.HTTPError as exc:
            raise PageSpeedError(f"PageSpeed request failed: {type(exc).__name__}") from None
        if resp.status_code != 200:
            raise PageSpeedError(_error_message(resp))
        lh = resp.json().get("lighthouseResult") or {}
        score = ((lh.get("categories") or {}).get("performance") or {}).get("score")
        audits = lh.get("audits") or {}
        return PageSpeedResult(
            url=url,
            score=round(score * 100) if score is not None else None,
            lcp_ms=(audits.get("largest-contentful-paint") or {}).get("numericValue"),
            fcp_ms=(audits.get("first-contentful-paint") or {}).get("numericValue"),
            report_url=report_url(url, strategy),
        )


def _error_message(resp: httpx.Response) -> str:
    try:
        err = resp.json().get("error", {})
        msg = err.get("message") or resp.text
    except ValueError:
        msg = resp.text
    return f"PageSpeed error {resp.status_code}: {msg[:200]}"
