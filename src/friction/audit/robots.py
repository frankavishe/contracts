"""robots.txt checks (Constitution I), cached per host, following RFC 9309 status rules."""

from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from friction.net import USER_AGENT, Pacer, request_with_retry


class RobotsChecker:
    def __init__(self, client: httpx.Client, pacer: Pacer | None = None,
                 user_agent: str = USER_AGENT):
        self._client = client
        self._pacer = pacer
        self._user_agent = user_agent
        self._cache: dict[str, RobotFileParser] = {}

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        parser = self._cache.get(origin)
        if parser is None:
            parser = self._cache[origin] = self._load(origin)
        return parser.can_fetch(self._user_agent, url)

    def _load(self, origin: str) -> RobotFileParser:
        parser = RobotFileParser()
        try:
            resp = request_with_retry(self._client, "GET", f"{origin}/robots.txt",
                                      pacer=self._pacer, max_attempts=1,
                                      follow_redirects=True)
        except httpx.HTTPError:
            parser.parse([])  # unreachable: allow; the page fetch reports the failure
            return parser
        if resp.status_code in (401, 403) or resp.status_code >= 500:
            parser.disallow_all = True
        elif resp.status_code >= 400:
            parser.allow_all = True
        else:
            parser.parse(resp.text.splitlines())
        return parser
