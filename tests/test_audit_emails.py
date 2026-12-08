"""US1: contact emails are collected during `friction audit` (T007)."""

from pathlib import Path

import httpx
from sqlmodel import Session, col, select

from friction.audit.pagespeed import PageSpeedClient
from friction.audit.robots import RobotsChecker
from friction.audit.service import Auditor, run_audit
from friction.models import Company, ContactEmail, Signal

from .conftest import load_fixture

FIXTURES = Path(__file__).parent / "fixtures"
HTML = {"content-type": "text/html"}
HOME = "https://clinic.co.tz/"
CONTACT = "https://clinic.co.tz/contact-us"


class PathWeb:
    """Host -> {path: fixture name | HTTP status | exception}. Unknown hosts fail DNS.

    http:// redirects to https://. Every request is recorded in `log`.
    """

    def __init__(self, sites, robots=None):
        self.sites = {h: dict(p) for h, p in sites.items()}
        self.robots = robots or {}
        self.log: list[str] = []

    def __call__(self, request):
        url = request.url
        self.log.append(str(url))
        if url.host == "www.googleapis.com":
            return httpx.Response(200, json=load_fixture("psi_mobile_fast.json"))
        if url.host not in self.sites:
            raise httpx.ConnectError("getaddrinfo failed")
        if url.path == "/robots.txt":
            body = self.robots.get(url.host)
            return httpx.Response(200, text=body) if body else httpx.Response(404)
        if url.scheme == "http":
            return httpx.Response(301, headers={"location": f"https://{url.host}{url.path}"})
        page = self.sites[url.host].get(url.path, 404)
        if isinstance(page, tuple) and page[0] == "redirect":
            return httpx.Response(301, headers={"location": page[1]})
        if isinstance(page, Exception):
            raise page
        if isinstance(page, int):
            return httpx.Response(page)
        return httpx.Response(200, headers=HTML,
                              text=(FIXTURES / page).read_text(encoding="utf-8"))

    def page_requests(self, path):
        return [u for u in self.log if u.startswith("https://clinic.co.tz" + path)]


def auditor(web):
    client = httpx.Client(transport=httpx.MockTransport(web))
    return Auditor(client, robots=RobotsChecker(client),
                   pagespeed=PageSpeedClient(client, "K", sleep=lambda s: None),
                   sleep=lambda s: None)


def site(contact=None, home="site_emails.html"):
    pages = {"/": home}
    if contact is not None:
        pages["/contact-us"] = contact
    return PathWeb({"clinic.co.tz": pages})


def add(engine, website="clinic.co.tz", place_id="A"):
    with Session(engine) as s:
        s.add(Company(place_id=place_id, name=place_id, website=website, review_count=10))
        s.commit()


def stored(engine):
    with Session(engine) as s:
        rows = s.exec(select(ContactEmail).order_by(col(ContactEmail.company_id),
                                                    col(ContactEmail.rank))).all()
        return [(r.rank, r.address, r.method, r.source_url) for r in rows]


def signal_codes(engine):
    with Session(engine) as s:
        return sorted(sig.code for sig in s.exec(select(Signal)).all())


def test_home_and_contact_page_stored_ranked_with_evidence(engine):
    add(engine)
    web = site("site_contact_page.html")
    run = run_audit(engine, auditor(web))
    assert run.found == 1 and run.skipped == 0 and run.error is None
    assert stored(engine) == [
        (0, "info@clinic.co.tz", "mailto", HOME),  # home mailto beats the contact-page mailto
        (1, "a@clinic.co.tz", "mailto", HOME),
        (2, "bookings@clinic.co.tz", "text", HOME),
        (3, "owner@clinic.co.tz", "text", HOME),
        (4, "hello@clinic.co.tz", "text", CONTACT),
        (5, "b@gmail.com", "mailto", HOME),
        (6, "owner@gmail.com", "text", CONTACT),
    ]
    assert len(web.page_requests("/contact-us")) == 1  # SC-004: one extra page request


def test_rerun_replaces_without_duplicates_and_clears(engine):
    add(engine)
    web = site("site_contact_page.html")
    run_audit(engine, auditor(web))
    first = stored(engine)
    run_audit(engine, auditor(web), force=True)
    assert stored(engine) == first

    web.sites["clinic.co.tz"] = {"/": "site_good.html"}  # addresses removed from the site
    run_audit(engine, auditor(web), force=True)
    assert stored(engine) == []



def test_contact_page_failures_keep_home_results(engine):
    baseline = None
    cases = {
        "500": (site(500), "HTTP 500"),
        "connect": (site(httpx.ConnectError("refused")), "refused"),
        "robots": (PathWeb({"clinic.co.tz": {"/": "site_emails.html",
                                             "/contact-us": "site_contact_page.html"}},
                           robots={"clinic.co.tz": "User-agent: *\nDisallow: /contact"}),
                   "blocked by robots.txt"),
    }
    for i, (name, (web, reason)) in enumerate(cases.items()):
        add(engine, place_id=f"C{i}")
        with Session(engine) as s:
            cid = s.exec(select(Company).where(Company.place_id == f"C{i}")).one().id
        run = run_audit(engine, auditor(web), company_id=cid)
        assert run.skipped == 0, name
        assert run.error and f"contact page {CONTACT}: " in run.error and reason in run.error, name
        with Session(engine) as s:
            rows = s.exec(select(ContactEmail).where(ContactEmail.company_id == cid)).all()
            assert rows and all(r.source_url == HOME for r in rows), name
            codes = sorted(sig.code for sig in
                           s.exec(select(Signal).where(Signal.company_id == cid)).all())
        baseline = codes if baseline is None else baseline
        assert codes == baseline, name
    # Retries stay bounded: a failing contact page costs at most two attempts.
    assert len(cases["500"][0].page_requests("/contact-us")) <= 2


def test_signals_unaffected_by_contact_page(engine):
    add(engine, place_id="ok")
    run_audit(engine, auditor(site("site_contact_page.html")))
    with_contact = signal_codes(engine)

    add(engine, place_id="fail")
    with Session(engine) as s:
        cid = s.exec(select(Company).where(Company.place_id == "fail")).one().id
    run_audit(engine, auditor(site(500)), company_id=cid)
    with Session(engine) as s:
        fail = sorted(sig.code for sig in
                      s.exec(select(Signal).where(Signal.company_id == cid)).all())
    assert sorted(set(with_contact)) == fail


def test_no_rows_without_a_readable_home_page(engine):
    with Session(engine) as s:
        s.add(Company(place_id="none", name="none", review_count=10))
        s.add(Company(place_id="down", name="down", website="https://down.co.tz",
                      review_count=9))
        s.add(Company(place_id="blocked", name="blocked", website="https://clinic.co.tz",
                      review_count=8))
        s.commit()
    web = PathWeb({"clinic.co.tz": {"/": "site_emails.html"}},
                  robots={"clinic.co.tz": "User-agent: *\nDisallow: /"})
    run = run_audit(engine, auditor(web))
    assert run.found == 3 and run.skipped == 0
    assert stored(engine) == []
    assert web.page_requests("/contact-us") == []


def _cid(engine, place_id):
    with Session(engine) as s:
        return s.exec(select(Company).where(Company.place_id == place_id)).one().id


def _rows(engine, cid):
    with Session(engine) as s:
        rows = s.exec(select(ContactEmail).where(ContactEmail.company_id == cid)
                      .order_by(col(ContactEmail.rank))).all()
        return [(r.address, r.source_url) for r in rows]


def test_contact_page_redirected_off_site_is_not_fetched(engine):
    """T017: FR-015, Constitution I — another host is never requested or stored."""
    add(engine, place_id="off")
    cid = _cid(engine, "off")
    web = PathWeb({"clinic.co.tz": {"/": "site_emails.html",
                                    "/contact-us": ("redirect", "https://forms.other.com/c")},
                   "forms.other.com": {"/c": "site_contact_page.html"}})
    run = run_audit(engine, auditor(web), company_id=cid)
    assert run.skipped == 0
    assert not [u for u in web.log if "forms.other.com" in u]
    rows = _rows(engine, cid)
    assert rows and all(src == HOME for _, src in rows)
    assert "hello@clinic.co.tz" not in [a for a, _ in rows]
    assert (f"contact page {CONTACT}: redirected off-site (forms.other.com)" in run.error)

    add(engine, place_id="plain")
    plain = _cid(engine, "plain")
    run_audit(engine, auditor(site(404)), company_id=plain)
    with Session(engine) as s:
        codes = {c: sorted(sig.code for sig in
                           s.exec(select(Signal).where(Signal.company_id == c)).all())
                 for c in (cid, plain)}
    assert codes[cid] == codes[plain]


def test_contact_page_same_site_redirect_records_final_url(engine):
    """T017: FR-005 — evidence is the page actually read."""
    add(engine, place_id="same")
    cid = _cid(engine, "same")
    web = PathWeb({"clinic.co.tz": {"/": "site_emails.html",
                                    "/contact-us": ("redirect", "/contact"),
                                    "/contact": "site_contact_page.html"}})
    run = run_audit(engine, auditor(web), company_id=cid)
    assert ("hello@clinic.co.tz", "https://clinic.co.tz/contact") in _rows(engine, cid)
    assert not (run.error and "contact page" in run.error)


def test_contact_page_redirect_loop_is_bounded(engine):
    add(engine, place_id="loop")
    cid = _cid(engine, "loop")
    web = PathWeb({"clinic.co.tz": {"/": "site_emails.html",
                                    "/contact-us": ("redirect", "/contact-us")}})
    run = run_audit(engine, auditor(web), company_id=cid)
    assert f"contact page {CONTACT}: too many redirects" in run.error
    assert len(web.page_requests("/contact-us")) <= 4
    assert _rows(engine, cid) and all(src == HOME for _, src in _rows(engine, cid))
