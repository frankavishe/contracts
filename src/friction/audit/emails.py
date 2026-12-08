"""Public contact emails on a lead's own website (phase 7, research R2–R6).

Extraction is pure: it reads HTML the audit already fetched. Addresses are evidence-backed
(page URL and method) but are not signals, so scores never depend on them.
"""

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

from sqlmodel import Session, col, func, select

from friction.audit.detectors import parse_page
from friction.models import Audit, ContactEmail

MAX_EMAILS = 20
MAX_ADDRESS = 254
_TEXT_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}")
_VALID = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,24}$")
_CONTACT = re.compile(r"contact|kontakt|wasiliana", re.IGNORECASE)
_STRIP = " \t\r\n.,;:()<>[]{}\"'"
_HIDDEN_TAGS = frozenset({"script", "style", "noscript", "template", "svg"})
ASSET_TLDS = frozenset({"png", "jpg", "jpeg", "gif", "svg", "webp", "avif", "bmp", "ico", "css",
                        "js", "json", "woff", "woff2", "ttf", "eot", "otf", "mp4", "webm", "pdf"})
PLACEHOLDER_DOMAINS = frozenset({"example.com", "example.org", "example.net", "domain.com",
                                 "email.com", "test.com", "yourdomain.com", "sentry.io",
                                 "wixpress.com"})
RESERVED_TLDS = frozenset({"example", "test", "invalid", "localhost"})  # RFC 2606 placeholders
NO_REPLY_LOCALS = frozenset({"noreply", "no-reply", "donotreply", "do-not-reply"})


@dataclass(frozen=True)
class EmailHit:
    address: str
    method: str  # mailto | text
    source_url: str


def normalize_email(raw: str) -> str | None:
    """A lowercase, valid, contact-looking address, or None (FR-003, FR-004)."""
    addr = (raw or "").strip(_STRIP).lower()
    if len(addr) > MAX_ADDRESS or not _VALID.match(addr):
        return None
    local, domain = addr.split("@")
    tld = domain.rsplit(".", 1)[1]
    if tld in ASSET_TLDS or tld in RESERVED_TLDS or local in NO_REPLY_LOCALS:
        return None
    if any(domain == d or domain.endswith("." + d) for d in PLACEHOLDER_DOMAINS):
        return None
    return addr


class _EmailParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.mailtos: list[str] = []
        self.text: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in _HIDDEN_TAGS:
            self._hidden += 1
        elif tag == "a":
            href = (dict(attrs).get("href") or "").strip()
            if href.lower().startswith("mailto:"):
                self.mailtos.append(href)

    def handle_endtag(self, tag):
        if tag in _HIDDEN_TAGS and self._hidden:
            self._hidden -= 1

    def handle_data(self, data):
        if not self._hidden:
            self.text.append(data)


def _mailto_addresses(href: str) -> list[str]:
    target = unquote(href[len("mailto:"):].split("?", 1)[0])
    return [part for part in re.split(r"[,;]", target) if part.strip()]


def extract_emails(html: str, page_url: str) -> list[EmailHit]:
    """mailto links first (document order), then visible-text addresses."""
    parser = _EmailParser()
    parser.feed(html)
    parser.close()
    hits: list[EmailHit] = []
    for href in parser.mailtos:
        for raw in _mailto_addresses(href):
            if addr := normalize_email(raw):
                hits.append(EmailHit(addr, "mailto", page_url))
    for raw in _TEXT_EMAIL.findall(" ".join(parser.text)):
        if addr := normalize_email(raw):
            hits.append(EmailHit(addr, "text", page_url))
    return hits


def site_host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _same_page(a: str, b: str) -> bool:
    pa, pb = urlsplit(a), urlsplit(b)
    return (site_host(a) == site_host(b)
            and (pa.path.rstrip("/") or "/") == (pb.path.rstrip("/") or "/")
            and pa.query == pb.query)


def find_contact_link(html: str, page_url: str) -> str | None:
    """The first same-site link whose address or text mentions contact (FR-002)."""
    home_host = site_host(page_url)
    for href, text in parse_page(html).links:
        if not href or href.lower().startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        url = urljoin(page_url, href).split("#", 1)[0]
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or site_host(url) != home_host:
            continue
        if _same_page(url, page_url):
            continue
        if _CONTACT.search(parts.path + "?" + parts.query) or _CONTACT.search(text):
            return url
    return None


def _own_domain(address: str, home_host: str) -> bool:
    domain = address.split("@")[1]
    return bool(home_host) and (domain == home_host or domain.endswith("." + home_host))


def rank_emails(hits: list[EmailHit], home_url: str) -> list[EmailHit]:
    """Dedupe keeping the best evidence, then rank (FR-006, FR-007, FR-016).

    "Own domain" is the domain of the final home page address, after redirects.
    """
    home_host = site_host(home_url)

    def key(item: tuple[int, EmailHit]):
        index, hit = item
        return (not _own_domain(hit.address, home_host), hit.method != "mailto",
                hit.source_url != home_url, index)

    best: dict[str, tuple[int, EmailHit]] = {}
    for item in enumerate(hits):
        current = best.get(item[1].address)
        if current is None:
            best[item[1].address] = item
        elif key(item)[1:3] < key(current)[1:3]:  # better evidence, keep first-seen order
            best[item[1].address] = (current[0], item[1])
    return [hit for _, hit in sorted(best.values(), key=key)][:MAX_EMAILS]


# --- storage ---------------------------------------------------------------------------------

def sync_emails(session: Session, company_id: int, audit_id: int,
                hits: list[EmailHit]) -> None:
    """Replace the company's stored addresses with this audit's result (FR-008)."""
    for row in session.exec(select(ContactEmail).where(ContactEmail.company_id == company_id)):
        session.delete(row)
    session.flush()
    for rank, hit in enumerate(hits[:MAX_EMAILS]):
        session.add(ContactEmail(company_id=company_id, audit_id=audit_id, address=hit.address,
                                 method=hit.method, source_url=hit.source_url, rank=rank))


def found_emails(session: Session, company_id: int) -> list[ContactEmail]:
    return list(session.exec(select(ContactEmail).where(ContactEmail.company_id == company_id)
                             .order_by(col(ContactEmail.rank))).all())


def best_email(session: Session, company_id: int) -> ContactEmail | None:
    found = found_emails(session, company_id)
    return found[0] if found else None


def count_run_emails(session: Session, run_id: int) -> int:
    stmt = (select(func.count()).select_from(ContactEmail)
            .join(Audit, col(Audit.id) == col(ContactEmail.audit_id))
            .where(Audit.run_id == run_id))
    return int(session.exec(stmt).one())
