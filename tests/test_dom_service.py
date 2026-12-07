from datetime import timedelta

import httpx
from sqlmodel import Session, select

from friction.audit.robots import RobotsChecker
from friction.dom.render import RenderError
from friction.dom.service import DomAuditor, run_dom_audit, select_dom_companies
from friction.models import Audit, Company, DomAudit, Run, Signal, utcnow

from .conftest import FIXTURES
from .fakes import FakeRenderer


def html(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def robots_client(rules: dict[str, str] | None = None) -> httpx.Client:
    rules = rules or {}

    def handler(request):
        body = rules.get(request.url.host)
        return httpx.Response(200, text=body) if body else httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def make_auditor(pages, tmp_path, robots=None, **fake_kwargs):
    renderer = FakeRenderer(pages, **fake_kwargs)
    auditor = DomAuditor(renderer, robots=RobotsChecker(robots_client(robots)),
                         screenshot_dir=tmp_path / "shots")
    return auditor, renderer


def add(engine, *, pid, website="", status=200, audited_ago=timedelta(days=1), review_count=10,
        business_status=None, basic=True) -> int:
    """A company plus (optionally) a basic audit with the given status."""
    url = website or f"https://{pid.lower()}.co.tz/"
    with Session(engine) as s:
        c = Company(place_id=pid, name=pid, website=url, review_count=review_count,
                    business_status=business_status)
        s.add(c)
        s.flush()
        if basic:
            s.add(Audit(company_id=c.id, requested_url=url, final_url=url, http_status=status,
                        audited_at=utcnow() - audited_ago))
        s.commit()
        return c.id


def signals(engine):
    with Session(engine) as s:
        rows = s.exec(select(Signal, Company).join(Company)).all()
        return sorted((c.place_id, sig.code) for sig, c in rows)


def dom_audits(engine):
    with Session(engine) as s:
        return s.exec(select(DomAudit).order_by(DomAudit.id)).all()


# --- US1 -------------------------------------------------------------------------------------

def test_bare_site_gets_both_signals_good_site_none(engine, tmp_path):
    add(engine, pid="BARE", review_count=20)
    add(engine, pid="CAL", review_count=10)
    auditor, _ = make_auditor({"https://bare.co.tz/": html("dom_bare.html"),
                               "https://cal.co.tz/": html("dom_booking_calendly.html")}, tmp_path)
    run = run_dom_audit(engine, auditor)

    assert run.stage == "dom-audit" and run.status == "success"
    assert (run.found, run.new, run.skipped) == (2, 2, 0)
    assert signals(engine) == [("BARE", "no_online_booking"), ("BARE", "no_whatsapp")]

    with Session(engine) as s:
        basic = s.exec(select(Audit).join(Company).where(Company.place_id == "BARE")).one()
        bare_dom, cal_dom = s.exec(select(DomAudit).order_by(DomAudit.id)).all()
        for sig in s.exec(select(Signal)).all():
            assert sig.audit_id == basic.id
            assert sig.evidence["dom_audit_id"] == bare_dom.id
            assert sig.evidence["screenshot"] == bare_dom.screenshot_path
            assert sig.evidence["checked"]
    assert bare_dom.booking_provider is None and bare_dom.has_whatsapp is False
    assert cal_dom.booking_provider == "Calendly" and cal_dom.has_whatsapp is True
    assert cal_dom.screenshot_path and cal_dom.screenshot_path.endswith(".png")
    assert cal_dom.basic_audit_id is not None and cal_dom.error is None


def test_stack_is_metadata_not_signal(engine, tmp_path):
    add(engine, pid="WP")
    auditor, _ = make_auditor({"https://wp.co.tz/": html("dom_wordpress.html")}, tmp_path)
    run_dom_audit(engine, auditor)
    [dom] = dom_audits(engine)
    assert dom.stack == ["WordPress"]
    assert all(code in ("no_online_booking", "no_whatsapp") for _, code in signals(engine))


# --- US2 -------------------------------------------------------------------------------------

def test_rerun_no_duplicates_and_prunes_fixed(engine, tmp_path):
    add(engine, pid="BARE")
    pages = {"https://bare.co.tz/": html("dom_bare.html")}
    auditor, _ = make_auditor(pages, tmp_path)
    run_dom_audit(engine, auditor)
    again = run_dom_audit(engine, auditor, force=True)
    assert (again.new, again.updated) == (0, 2)
    assert signals(engine) == [("BARE", "no_online_booking"), ("BARE", "no_whatsapp")]
    with Session(engine) as s:
        latest = s.exec(select(DomAudit).order_by(DomAudit.id.desc())).first()
        for sig in s.exec(select(Signal)).all():
            assert sig.evidence["dom_audit_id"] == latest.id  # evidence refreshed

    pages["https://bare.co.tz/"] = html("dom_booking_calendly.html")  # owner added booking
    run_dom_audit(engine, auditor, force=True)
    assert signals(engine) == []


def test_only_reachable_open_companies_are_eligible(engine, tmp_path):
    add(engine, pid="OK")
    add(engine, pid="ERR", status=500)
    add(engine, pid="NOSTATUS", status=None)  # unreachable or robots-blocked in 002
    add(engine, pid="NEVER", basic=False)
    add(engine, pid="CLOSED", business_status="CLOSED_PERMANENTLY")
    with Session(engine) as s:  # no website
        c = Company(place_id="NOSITE", name="NOSITE")
        s.add(c)
        s.flush()
        s.add(Audit(company_id=c.id, http_status=200))
        s.commit()
    auditor, renderer = make_auditor({"https://ok.co.tz/": html("dom_bare.html")}, tmp_path)
    run = run_dom_audit(engine, auditor)
    assert renderer.calls == ["https://ok.co.tz/"]
    assert run.found == 1


def test_latest_basic_audit_decides_eligibility(engine, tmp_path):
    cid = add(engine, pid="WAS_OK", audited_ago=timedelta(days=3))
    with Session(engine) as s:  # a newer basic audit found it unreachable
        s.add(Audit(company_id=cid, requested_url="https://was_ok.co.tz/", http_status=503,
                    audited_at=utcnow()))
        s.commit()
        assert select_dom_companies(s, limit=10) == []


def test_recent_dom_audit_skipped_unless_forced(engine, tmp_path):
    add(engine, pid="BARE")
    auditor, renderer = make_auditor({"https://bare.co.tz/": html("dom_bare.html")}, tmp_path)
    run_dom_audit(engine, auditor)
    second = run_dom_audit(engine, auditor)
    assert (second.found, second.skipped) == (0, 0)
    assert len(renderer.calls) == 1
    run_dom_audit(engine, auditor, force=True)
    assert len(renderer.calls) == 2


def test_company_filter(engine, tmp_path):
    add(engine, pid="A")
    b = add(engine, pid="B")
    auditor, renderer = make_auditor({"https://a.co.tz/": html("dom_bare.html"),
                                      "https://b.co.tz/": html("dom_bare.html")}, tmp_path)
    run_dom_audit(engine, auditor, company_id=b)
    assert renderer.calls == ["https://b.co.tz/"]


def test_robots_disallow_keeps_existing_signals(engine, tmp_path):
    add(engine, pid="BARE")
    auditor, _ = make_auditor({"https://bare.co.tz/": html("dom_bare.html")}, tmp_path)
    run_dom_audit(engine, auditor)
    assert len(signals(engine)) == 2

    blocked, renderer = make_auditor({"https://bare.co.tz/": html("dom_booking_calendly.html")},
                                     tmp_path, robots={"bare.co.tz": "User-agent: *\nDisallow: /"})
    run = run_dom_audit(engine, blocked, force=True)
    assert renderer.calls == []
    assert run.skipped == 1 and run.status == "success"
    assert len(signals(engine)) == 2
    assert dom_audits(engine)[-1].error == "blocked by robots.txt"
    assert dom_audits(engine)[-1].has_whatsapp is None


def test_render_error_isolated_and_keeps_signals(engine, tmp_path):
    add(engine, pid="SLOW", review_count=20)
    add(engine, pid="BARE", review_count=10)
    pages = {"https://slow.co.tz/": html("dom_bare.html"),
             "https://bare.co.tz/": html("dom_bare.html")}
    auditor, _ = make_auditor(pages, tmp_path)
    run_dom_audit(engine, auditor)

    pages["https://slow.co.tz/"] = RenderError("timeout after 20s")
    run = run_dom_audit(engine, auditor, force=True)
    assert run.status == "success"
    assert (run.found, run.skipped) == (1, 1)
    assert "timeout after 20s" in run.error
    assert ("SLOW", "no_whatsapp") in signals(engine)
    with Session(engine) as s:
        err = s.exec(select(DomAudit).where(DomAudit.error.is_not(None))).one()
        assert err.error == "timeout after 20s"


def test_unexpected_error_does_not_fail_run(engine, tmp_path):
    add(engine, pid="BAD", review_count=20)
    add(engine, pid="BARE", review_count=10)
    auditor, _ = make_auditor({"https://bad.co.tz/": RuntimeError("boom"),
                               "https://bare.co.tz/": html("dom_bare.html")}, tmp_path)
    run = run_dom_audit(engine, auditor)
    assert run.status == "success" and (run.found, run.skipped) == (1, 1)
    assert "RuntimeError: boom" in run.error
    with Session(engine) as s:
        assert s.exec(select(Run)).one().finished_at is not None


def test_failed_screenshot_still_stores_signals(engine, tmp_path):
    add(engine, pid="BARE")
    auditor, _ = make_auditor({"https://bare.co.tz/": html("dom_bare.html")}, tmp_path,
                              screenshot_fails=True)
    run_dom_audit(engine, auditor)
    with Session(engine) as s:
        sigs = s.exec(select(Signal)).all()
    assert len(sigs) == 2
    assert all(sig.evidence["screenshot"] == "unavailable" for sig in sigs)


def test_final_url_from_basic_audit_is_rendered(engine, tmp_path):
    with Session(engine) as s:
        c = Company(place_id="R", name="R", website="r.co.tz")
        s.add(c)
        s.flush()
        s.add(Audit(company_id=c.id, requested_url="https://r.co.tz",
                    final_url="https://www.r.co.tz/home", http_status=200))
        s.commit()
    auditor, renderer = make_auditor({"https://www.r.co.tz/home": html("dom_bare.html")},
                                     tmp_path)
    run_dom_audit(engine, auditor)
    assert renderer.calls == ["https://www.r.co.tz/home"]
