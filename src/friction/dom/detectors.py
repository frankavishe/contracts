"""Conversion detectors on rendered pages (Constitution II, research R10).

Booking and WhatsApp rules reuse the 002 patterns so both stages agree on what counts.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from html.parser import HTMLParser

from friction.audit.detectors import WHATSAPP_MARKERS, Finding
from friction.dom.render import RenderedPage

BOOKING_PROVIDERS: dict[str, tuple[str, ...]] = {
    "Calendly": ("calendly.com",),
    "SimplyBook.me": ("simplybook.",),
    "Setmore": ("setmore.com",),
    "Acuity Scheduling": ("acuityscheduling.com", "as.me/"),
    "Fresha": ("fresha.com",),
    "Square Appointments": ("squareup.com/appointments", "square.site/book"),
    "Booksy": ("booksy.com",),
}
GENERIC_BOOKING = "generic"
# Like 002's BOOKING_RE, but anchored at a word start so "facebook.com" is not a booking link.
BOOKING_WORD_RE = re.compile(r"\b(?:book|appointment|schedul|reserv|miadi)", re.IGNORECASE)
DATE_INPUT_TYPES = frozenset({"date", "time", "datetime-local"})

# platform -> (URL/markup substrings, generator meta substrings)
STACK_MARKERS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "WordPress": (("/wp-content/", "/wp-includes/"), ("wordpress",)),
    "Wix": (("static.wixstatic.com", "static.parastorage.com"), ("wix.com",)),
    "Squarespace": (("static1.squarespace.com", "squarespace-cdn.com"), ("squarespace",)),
    "Shopify": (("cdn.shopify.com", "shopify.theme"), ("shopify",)),
    "Webflow": (("data-wf-site", "assets.website-files.com"), ("webflow",)),
    "Joomla": (("/media/jui/",), ("joomla",)),
    "Drupal": (("/sites/default/files/",), ("drupal",)),
    "GoDaddy Website Builder": (("img1.wsimg.com",), ("go daddy", "godaddy")),
    "Google Sites": (("sites.google.com",), ("google sites",)),
}


@dataclass(frozen=True)
class MarkupFacts:
    urls: tuple[str, ...]  # every src/href/data-href/action attribute value, lowercased
    has_date_form: bool
    generator: str  # lowercased <meta name="generator"> content


class _MarkupParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls: list[str] = []
        self.has_date_form = False
        self.generator = ""
        self._form_depth = 0

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        for key in ("src", "href", "data-href", "action"):
            if a.get(key):
                self.urls.append(a[key].strip().lower())
        if tag == "form":
            self._form_depth += 1
        elif tag == "input" and self._form_depth and a.get("type", "").lower() in DATE_INPUT_TYPES:
            self.has_date_form = True
        elif tag == "meta" and a.get("name", "").lower() == "generator":
            self.generator = a.get("content", "").lower()

    def handle_endtag(self, tag):
        if tag == "form" and self._form_depth:
            self._form_depth -= 1


@lru_cache(maxsize=16)
def parse_markup(html: str) -> MarkupFacts:
    p = _MarkupParser()
    p.feed(html)
    p.close()
    return MarkupFacts(tuple(p.urls), p.has_date_form, p.generator)


def _all_urls(page: RenderedPage) -> list[str]:
    facts = parse_markup(page.html)
    return ([href.lower() for href, _ in page.links] + [u.lower() for u in page.frame_urls]
            + list(facts.urls))


def booking_provider(page: RenderedPage) -> str | None:
    """Known provider name, GENERIC_BOOKING for a booking link/form, or None."""
    urls = _all_urls(page)
    for name, markers in BOOKING_PROVIDERS.items():
        if any(m in u for u in urls for m in markers):
            return name
    if any(BOOKING_WORD_RE.search(href) or BOOKING_WORD_RE.search(text)
           for href, text in page.links):
        return GENERIC_BOOKING
    if parse_markup(page.html).has_date_form:
        return GENERIC_BOOKING
    return None


def has_whatsapp(page: RenderedPage) -> bool:
    """A WhatsApp link, data-href or frame. A plain-text number does not count."""
    return any(m in u for u in _all_urls(page) for m in WHATSAPP_MARKERS)


def detect_stack(page: RenderedPage) -> list[str]:
    """Platforms the site is built on (metadata only, never a signal)."""
    facts = parse_markup(page.html)
    haystack = page.html.lower()
    found = {name for name, (markers, generators) in STACK_MARKERS.items()
             if any(m in haystack for m in markers)
             or any(g in facts.generator for g in generators)}
    return sorted(found)


def _evidence(page: RenderedPage, dom_audit_id: int, checked: list[str]) -> dict:
    return {
        "url": page.requested_url,
        "final_url": page.final_url,
        "dom_audit_id": dom_audit_id,
        "screenshot": page.screenshot_path or "unavailable",
        "checked": checked,
    }


def no_online_booking(page: RenderedPage, dom_audit_id: int) -> Finding | None:
    if booking_provider(page) is not None:
        return None
    checked = sorted(BOOKING_PROVIDERS) + ["booking/appointment link", "form with a date field"]
    return Finding("no_online_booking", 6, _evidence(page, dom_audit_id, checked))


def no_whatsapp(page: RenderedPage, dom_audit_id: int) -> Finding | None:
    if has_whatsapp(page):
        return None
    return Finding("no_whatsapp", 5, _evidence(page, dom_audit_id, list(WHATSAPP_MARKERS)))


DomDetector = Callable[[RenderedPage, int], Finding | None]
DOM_DETECTORS: list[DomDetector] = [no_online_booking, no_whatsapp]
DOM_CODES = frozenset(d.__name__ for d in DOM_DETECTORS)  # detector name == signal code


def detect_dom(page: RenderedPage, dom_audit_id: int) -> list[Finding]:
    return [f for d in DOM_DETECTORS if (f := d(page, dom_audit_id)) is not None]
