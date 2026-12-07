"""002 (audit) and 003 (dom-audit) never prune or overwrite each other's signals (FR-008)."""

import pytest
from sqlmodel import Session, select

from friction.audit.detectors import Finding
from friction.audit.service import AUDIT_CODES, run_audit
from friction.audit.signals import sync_signals
from friction.dom.detectors import DOM_CODES
from friction.dom.service import run_dom_audit
from friction.models import Audit, Company, Signal

from .test_audit_service import FakeWeb
from .test_audit_service import make_auditor as make_basic_auditor
from .test_dom_service import html
from .test_dom_service import make_auditor as make_dom_auditor


def codes(engine):
    with Session(engine) as s:
        return sorted(sig.code for sig in s.exec(select(Signal)).all())


def test_code_sets_are_disjoint():
    assert AUDIT_CODES.isdisjoint(DOM_CODES)
    assert DOM_CODES == {"no_online_booking", "no_whatsapp"}


def test_stages_do_not_prune_each_other(engine, tmp_path):
    with Session(engine) as s:
        s.add(Company(place_id="C", name="C", website="https://old.co.tz"))
        s.commit()
    web = FakeWeb({"old.co.tz": "site_no_viewport.html"})
    run_audit(engine, make_basic_auditor(web, pagespeed=False))
    assert codes(engine) == ["no_mobile_viewport"]

    dom, _ = make_dom_auditor({"https://old.co.tz/": html("dom_bare.html")}, tmp_path)
    run_dom_audit(engine, dom)
    assert codes(engine) == ["no_mobile_viewport", "no_online_booking", "no_whatsapp"]

    # A basic re-audit detecting only its own codes must keep the DOM signals...
    run_audit(engine, make_basic_auditor(web, pagespeed=False), force=True)
    assert codes(engine) == ["no_mobile_viewport", "no_online_booking", "no_whatsapp"]

    # ...and after the owner fixes the viewport, only the 002 signal goes.
    web.pages["old.co.tz"] = "site_good.html"
    run_audit(engine, make_basic_auditor(web, pagespeed=False), force=True)
    assert codes(engine) == ["no_online_booking", "no_whatsapp"]

    # A DOM re-run with booking + WhatsApp present removes only DOM signals.
    with Session(engine) as s:
        s.add(Signal(company_id=1, audit_id=1, code="ssl_invalid", severity=7,
                     evidence={"url": "x"}))
        s.commit()
    dom, _ = make_dom_auditor({"https://old.co.tz/": html("dom_booking_calendly.html")}, tmp_path)
    run_dom_audit(engine, dom, force=True)
    assert codes(engine) == ["ssl_invalid"]


def test_sync_signals_never_touches_unowned_codes(engine):
    with Session(engine) as s:
        c = Company(place_id="X", name="X")
        s.add(c)
        s.flush()
        a = Audit(company_id=c.id)
        s.add(a)
        s.flush()
        s.add(Signal(company_id=c.id, audit_id=a.id, code="no_website", severity=9,
                     evidence={"source": "places"}))
        s.add(Signal(company_id=c.id, audit_id=a.id, code="no_whatsapp", severity=5,
                     evidence={"url": "u"}))
        s.commit()
        new, updated = sync_signals(s, c.id, a.id, [], owned=DOM_CODES)
        s.commit()
        assert (new, updated) == (0, 0)
        assert [sig.code for sig in s.exec(select(Signal)).all()] == ["no_website"]

        with pytest.raises(ValueError):
            sync_signals(s, c.id, a.id, [Finding("no_website", 9, {"x": 1})], owned=DOM_CODES)


def test_unchecked_owned_codes_are_kept(engine):
    with Session(engine) as s:
        c = Company(place_id="Y", name="Y")
        s.add(c)
        s.flush()
        a = Audit(company_id=c.id)
        s.add(a)
        s.flush()
        s.add(Signal(company_id=c.id, audit_id=a.id, code="no_whatsapp", severity=5,
                     evidence={"url": "u"}))
        s.commit()
        sync_signals(s, c.id, a.id, [], owned=DOM_CODES, unchecked=DOM_CODES)
        s.commit()
        assert len(s.exec(select(Signal)).all()) == 1

