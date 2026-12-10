from datetime import timedelta
from pathlib import Path

import httpx
from sqlmodel import Session, select

from friction.audit.pagespeed import PageSpeedClient
from friction.audit.robots import RobotsChecker
from friction.audit.service import Auditor, run_audit, select_companies
from friction.models import Audit, Company, Signal, utcnow

from .conftest import load_fixture

FIXTURES = Path(__file__).parent / "fixtures"
HTML = {"content-type": "text/html"}


class FakeWeb:
    """Host -> page fixture name. Hosts not listed fail DNS. http:// redirects to https://."""

    def __init__(self, pages, robots=None, psi="psi_mobile_fast.json"):
        self.pages = dict(pages)
        self.robots = robots or {}
        self.psi = psi

    def __call__(self, request):
        host = request.url.host
        if host == "www.googleapis.com":
            if self.psi is None:
                return httpx.Response(500, json={"error": {"message": "quota"}})
            return httpx.Response(200, json=load_fixture(self.psi))
        if host not in self.pages:
            raise httpx.ConnectError("getaddrinfo failed")
        if request.url.path == "/robots.txt":
            body = self.robots.get(host)
            return httpx.Response(200, text=body) if body else httpx.Response(404)
        if request.url.scheme == "http":
            return httpx.Response(301, headers={"location": f"https://{host}/"})
        page = self.pages[host]
        if isinstance(page, int):
            return httpx.Response(page)
        return httpx.Response(200, headers=HTML,
                              text=(FIXTURES / page).read_text(encoding="utf-8"))


def make_auditor(web, pagespeed=True):
    client = httpx.Client(transport=httpx.MockTransport(web))
    psi = PageSpeedClient(client, "K", sleep=lambda s: None) if pagespeed else None
    return Auditor(client, robots=RobotsChecker(client), pagespeed=psi, sleep=lambda s: None)


def add(engine, **companies):
    with Session(engine) as s:
        for i, (pid, website) in enumerate(companies.items()):
            s.add(Company(place_id=pid, name=pid, website=website, review_count=100 - i))
        s.commit()


def signals(engine):
    with Session(engine) as s:
        rows = s.exec(select(Signal, Company).join(Company)).all()
        return sorted((c.place_id, sig.code) for sig, c in rows)


def test_audit_stores_expected_signals(engine):
    add(engine, A=None, B="https://good.co.tz", C="old.co.tz", D="https://gone.co.tz")
    web = FakeWeb({"good.co.tz": "site_good.html", "old.co.tz": "site_no_viewport.html"},
                  psi="psi_mobile_slow.json")
    run = run_audit(engine, make_auditor(web))
    assert run.status == "success" and run.stage == "audit"
    assert run.found == 4 and run.skipped == 0
    assert signals(engine) == [
        ("A", "no_website"),
        ("B", "slow_mobile"),
        ("C", "no_mobile_viewport"), ("C", "slow_mobile"),
        ("D", "site_unreachable"),
    ]
    assert run.new == 5
    with Session(engine) as s:
        assert len(s.exec(select(Audit)).all()) == 4
        for sig in s.exec(select(Signal)).all():
            assert sig.evidence  # Principle II


def test_reaudit_no_duplicates_and_prunes_fixed(engine):
    add(engine, C="https://old.co.tz")
    web = FakeWeb({"old.co.tz": "site_no_viewport.html"})
    run_audit(engine, make_auditor(web))
    assert signals(engine) == [("C", "no_mobile_viewport")]

    again = run_audit(engine, make_auditor(web), force=True)
    assert again.new == 0 and again.updated == 1
    assert signals(engine) == [("C", "no_mobile_viewport")]

    web.pages["old.co.tz"] = "site_good.html"  # the owner fixed the site
    run_audit(engine, make_auditor(web), force=True)
    assert signals(engine) == []


def test_recent_audits_skipped_unless_forced(engine):
    add(engine, A=None, B=None)
    web = FakeWeb({})
    assert run_audit(engine, make_auditor(web)).found == 2
    assert run_audit(engine, make_auditor(web)).found == 0
    assert run_audit(engine, make_auditor(web), force=True, limit=1).found == 1
    with Session(engine) as s:
        for a in s.exec(select(Audit)).all():
            a.audited_at = utcnow() - timedelta(days=8)
            s.add(a)
        s.commit()
        assert len(select_companies(s, limit=10, stale_days=7)) == 2


def test_closed_companies_and_company_filter(engine):
    with Session(engine) as s:
        s.add(Company(place_id="X", name="X", business_status="CLOSED_PERMANENTLY"))
        s.add(Company(place_id="Y", name="Y"))
        s.add(Company(place_id="Z", name="Z"))
        s.commit()
        ids = {c.place_id: c.id for c in s.exec(select(Company)).all()}
        assert {c.place_id for c in select_companies(s, limit=10)} == {"Y", "Z"}
        assert [c.place_id for c in select_companies(s, limit=10, company_id=ids["Z"])] == ["Z"]


def test_one_company_error_does_not_fail_run(engine):
    add(engine, A=None, B="https://good.co.tz")
    auditor = make_auditor(FakeWeb({"good.co.tz": "site_good.html"}))
    original = auditor.audit

    def flaky(company):
        if company.place_id == "A":
            raise RuntimeError("boom")
        return original(company)

    auditor.audit = flaky
    run = run_audit(engine, auditor)
    assert run.status == "success"
    assert run.found == 1 and run.skipped == 1
    assert "boom" in run.error
    with Session(engine) as s:  # an errored company gets no Audit row, so it is retried
        assert len(s.exec(select(Audit)).all()) == 1


def test_robots_block_keeps_existing_signals(engine):
    add(engine, C="https://old.co.tz")
    web = FakeWeb({"old.co.tz": "site_no_viewport.html"})
    run_audit(engine, make_auditor(web))
    web.robots["old.co.tz"] = "User-agent: *\nDisallow: /\n"
    run_audit(engine, make_auditor(web), force=True)
    assert signals(engine) == [("C", "no_mobile_viewport")]
    with Session(engine) as s:
        last = s.exec(select(Audit).order_by(Audit.id.desc())).first()
        assert last.error == "blocked by robots.txt"


def test_pagespeed_failure_keeps_slow_mobile_and_is_noted(engine):
    add(engine, B="https://good.co.tz")
    web = FakeWeb({"good.co.tz": "site_good.html"}, psi="psi_mobile_slow.json")
    run_audit(engine, make_auditor(web))
    assert signals(engine) == [("B", "slow_mobile")]
    web.psi = None  # PSI now errors
    run = run_audit(engine, make_auditor(web), force=True)
    assert run.status == "success" and run.skipped == 0
    assert "PageSpeed error 500" in run.error
    assert signals(engine) == [("B", "slow_mobile")]
    # without a PageSpeed client the existing signal is kept too
    run_audit(engine, make_auditor(web, pagespeed=False), force=True)
    assert signals(engine) == [("B", "slow_mobile")]


def test_progress_and_stop(engine):
    add(engine, A=None, B=None, C=None)
    calls = []
    run = run_audit(engine, make_auditor(FakeWeb({})), progress=lambda d, t: calls.append((d, t)),
                    should_stop=lambda: len(calls) >= 2)
    assert calls == [(0, 3), (1, 3)]
    assert run.status == "stopped" and run.found == 1 and run.finished_at is not None
