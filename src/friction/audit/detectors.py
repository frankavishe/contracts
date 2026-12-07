"""Friction detectors (Constitution II): one function per signal, each with evidence."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from html.parser import HTMLParser

from friction.audit.fetch import SiteSnapshot
from friction.audit.pagespeed import PageSpeedResult
from friction.models import Company

CONTACT_HREF_PREFIXES = ("tel:", "mailto:")
WHATSAPP_MARKERS = ("wa.me/", "api.whatsapp.com", "whatsapp.com/send")
BOOKING_RE = re.compile(r"book|booking|appointment|schedule|reserv|miadi", re.IGNORECASE)
SLOW_SCORE = 50
SLOW_LCP_MS = 4000


@dataclass(frozen=True)
class Finding:
    code: str
    severity: int
    evidence: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.evidence:
            raise ValueError(f"signal {self.code!r} has no evidence")
        if not 1 <= self.severity <= 10:
            raise ValueError(f"signal {self.code!r} severity {self.severity} not in 1..10")


@dataclass(frozen=True)
class PageFacts:
    has_viewport: bool
    has_form: bool
    links: tuple[tuple[str, str], ...]  # (href, text)


class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.has_viewport = False
        self.has_form = False
        self.links: list[list[str]] = []
        self._in_link = False

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta" and a.get("name", "").strip().lower() == "viewport":
            self.has_viewport = True
        elif tag == "form":
            self.has_form = True
        elif tag == "a":
            self.links.append([a.get("href", "").strip(), ""])
            self._in_link = True

    def handle_endtag(self, tag):
        if tag == "a":
            self._in_link = False

    def handle_data(self, data):
        if self._in_link and self.links:
            self.links[-1][1] += data


@lru_cache(maxsize=16)
def parse_page(html: str) -> PageFacts:
    p = _PageParser()
    p.feed(html)
    p.close()
    return PageFacts(p.has_viewport, p.has_form,
                     tuple((href, " ".join(text.split())) for href, text in p.links))


def has_contact_or_booking(facts: PageFacts) -> bool:
    if facts.has_form:
        return True
    for href, text in facts.links:
        low = href.lower()
        if low.startswith(CONTACT_HREF_PREFIXES) or any(m in low for m in WHATSAPP_MARKERS):
            return True
        if BOOKING_RE.search(href) or BOOKING_RE.search(text):
            return True
    return False


Detector = Callable[[Company, SiteSnapshot | None, PageSpeedResult | None], Finding | None]


def no_website(company, snap, psi):
    if company.website:
        return None
    return Finding("no_website", 9, {"source": "google_places", "place_id": company.place_id,
                                     "maps_url": company.maps_url})


def site_unreachable(company, snap, psi):
    if snap is None or snap.blocked_by_robots or snap.reachable:
        return None
    if snap.status is not None:
        return Finding("site_unreachable", 8, {"url": snap.requested_url,
                                               "final_url": snap.final_url,
                                               "status": snap.status})
    if snap.error:
        return Finding("site_unreachable", 8, {"url": snap.requested_url, "error": snap.error})
    return None  # only an SSL failure: reported by ssl_invalid


def ssl_invalid(company, snap, psi):
    if snap is None or not snap.ssl_error:
        return None
    return Finding("ssl_invalid", 7, {"url": snap.requested_url, "error": snap.ssl_error})


def no_https_redirect(company, snap, psi):
    if snap is None or not snap.reachable or snap.http_redirects_to_https is not False:
        return None
    return Finding("no_https_redirect", 4, {"url": snap.http_probe_url,
                                            "final_url": snap.http_final_url})


def slow_mobile(company, snap, psi):
    if psi is None:
        return None
    score, lcp = psi.score, psi.lcp_ms
    slow_score = score is not None and score < SLOW_SCORE
    slow_lcp = lcp is not None and lcp > SLOW_LCP_MS
    if not (slow_score or slow_lcp):
        return None
    if (score is not None and score < 30) or (lcp is not None and lcp > 8000):
        severity = 8
    elif (score is not None and score < 40) or (lcp is not None and lcp > 6000):
        severity = 7
    else:
        severity = 6
    return Finding("slow_mobile", severity, {
        "url": psi.url, "score": score,
        "lcp_ms": round(lcp) if lcp is not None else None,
        "fcp_ms": round(psi.fcp_ms) if psi.fcp_ms is not None else None,
        "report_url": psi.report_url,
    })


def no_mobile_viewport(company, snap, psi):
    if snap is None or snap.html is None or parse_page(snap.html).has_viewport:
        return None
    return Finding("no_mobile_viewport", 5, {"url": snap.final_url})


def no_contact_or_booking(company, snap, psi):
    if snap is None or snap.html is None or has_contact_or_booking(parse_page(snap.html)):
        return None
    return Finding("no_contact_or_booking", 5, {
        "url": snap.final_url,
        "checked": ["tel:", "mailto:", "WhatsApp link", "<form>",
                    "booking/appointment link"],
    })


DETECTORS: list[Detector] = [
    no_website, site_unreachable, ssl_invalid, no_https_redirect, slow_mobile,
    no_mobile_viewport, no_contact_or_booking,
]


def detect(company: Company, snap: SiteSnapshot | None,
           psi: PageSpeedResult | None) -> list[Finding]:
    return [f for d in DETECTORS if (f := d(company, snap, psi)) is not None]
