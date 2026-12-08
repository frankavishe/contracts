"""Dashboard suppression list (spec 008 US2, contracts/http.md). FakeSender only."""

import re

import pytest
from sqlmodel import Session, select

from friction.models import (Audit, ContactEmail, LeadReview, LeadScore, OutreachMessage,
                             Suppression)
from friction.outreach.suppression import add_suppression
from friction.review.service import set_review
from friction.scoring.service import run_scoring

from .fakes import FakeSender, smtp_settings
from .test_scoring import seed
from .test_web import EVIL, SAME
from .test_web_send import make_client


@pytest.fixture
def client(engine, tmp_path):
    return make_client(engine, smtp_settings(tmp_path), FakeSender())


@pytest.fixture
def found(engine):
    """A to_contact lead with two found emails and one earlier sent message."""
    lead = seed(engine, "Slow", [("slow_mobile", 8)])
    run_scoring(engine)
    with Session(engine) as s:
        set_review(s, lead, "to_contact")
        audit = s.exec(select(Audit).where(Audit.company_id == lead)).first()
        for rank, address in enumerate(("info@slow.co.tz", "owner@gmail.com")):
            s.add(ContactEmail(company_id=lead, audit_id=audit.id, address=address,
                               method="mailto", source_url="https://slow.co.tz/", rank=rank))
        s.add(OutreachMessage(company_id=lead, recipient="boss@slow.co.tz", subject="Hi",
                              body="b", status="sent"))
        s.commit()
    return lead


def entries(engine):
    with Session(engine) as s:
        return s.exec(select(Suppression)).all()


def prefill(client, cid):
    html = client.get(f"/leads/{cid}").text
    return re.search(r'<input type="email" name="to" value="([^"]*)"', html).group(1)


def suppress_forms(html, cid):
    return re.findall(rf'action="/leads/{cid}/suppress">\s*<input type="hidden" name="address" '
                      r'value="([^"]*)"', html)


def test_lead_page_flags_and_forms(client, engine, found):
    html = client.get(f"/leads/{found}").text
    assert suppress_forms(html, found) == ["info@slow.co.tz", "owner@gmail.com",
                                           "boss@slow.co.tz"]
    assert "Last recipient: boss@slow.co.tz" in html
    assert '<option value="opt_out" selected>' in html and 'maxlength="500"' in html
    with Session(engine) as s:
        add_suppression(s, "info@slow.co.tz", "bounce")
    html = client.get(f"/leads/{found}").text
    assert "suppressed (bounce)" in html
    assert suppress_forms(html, found) == ["owner@gmail.com", "boss@slow.co.tz"]
    assert 'href="/suppressions"' in html


def test_suppress_from_lead_page(client, engine, found):
    r = client.post(f"/leads/{found}/suppress", headers=SAME,
                    data={"address": "boss@slow.co.tz", "reason": "opt_out",
                          "note": "asked by reply"})
    assert r.status_code == 303 and r.headers["location"] == f"/leads/{found}"
    [entry] = entries(engine)
    assert (entry.value, entry.kind, entry.reason, entry.note, entry.company_id) == \
        ("boss@slow.co.tz", "address", "opt_out", "asked by reply", found)
    assert "suppressed (opt_out)" in client.get(f"/leads/{found}").text


def test_suppress_from_lead_page_errors(client, engine, found):
    bad = client.post(f"/leads/{found}/suppress", headers=SAME, data={"address": "nope"})
    assert bad.status_code == 400
    missing = client.post("/leads/999/suppress", headers=SAME, data={"address": "a@b.co.tz"})
    assert missing.status_code == 404
    assert entries(engine) == []


def test_prefill_skips_suppressed_and_removal_restores(client, engine, found):
    assert prefill(client, found) == "boss@slow.co.tz"
    with Session(engine) as s:
        boss, _ = add_suppression(s, "boss@slow.co.tz", "opt_out")
    assert prefill(client, found) == "info@slow.co.tz"
    with Session(engine) as s:
        add_suppression(s, "info@slow.co.tz", "opt_out")
    assert prefill(client, found) == "owner@gmail.com"
    with Session(engine) as s:
        add_suppression(s, "gmail.com", "manual")
    assert prefill(client, found) == ""
    r = client.post(f"/suppressions/{boss.id}/delete", headers=SAME)
    assert r.status_code == 303
    assert prefill(client, found) == "boss@slow.co.tz"


def test_list_page(client, engine, found):
    assert "The suppression list is empty." in client.get("/suppressions").text
    with Session(engine) as s:
        add_suppression(s, "boss@slow.co.tz", "opt_out", "said no", found)
        add_suppression(s, "spa.co.tz", "manual")
    html = client.get("/suppressions").text
    assert html.index("spa.co.tz") < html.index("boss@slow.co.tz")
    assert f'<a href="/leads/{found}">Slow</a>' in html and "said no" in html
    assert "<td>domain</td>" in html and "<td>address</td>" in html


def test_add_on_list_page(client, engine):
    r = client.post("/suppressions", headers=SAME,
                    data={"value": "A@B.co.tz", "reason": "bounce", "note": ""})
    assert r.status_code == 303 and r.headers["location"] == "/suppressions?added=a%40b.co.tz"
    assert "Suppressed a@b.co.tz." in client.get(r.headers["location"]).text
    [entry] = entries(engine)
    assert (entry.reason, entry.company_id, entry.note) == ("bounce", None, None)

    r = client.post("/suppressions", headers=SAME, data={"value": "spa.co.tz"})
    page = client.get(r.headers["location"]).text
    assert "Every address at spa.co.tz and its subdomains is now blocked." in page
    assert "shared mail service" not in page
    r = client.post("/suppressions", headers=SAME, data={"value": "gmail.com"})
    assert "shared mail service" in client.get(r.headers["location"]).text

    r = client.post("/suppressions", headers=SAME, data={"value": "a@b.co.tz", "reason": "manual"})
    assert r.headers["location"] == "/suppressions?exists=a%40b.co.tz"
    assert "was already on the list. Nothing changed." in client.get(r.headers["location"]).text
    assert [e.reason for e in entries(engine) if e.value == "a@b.co.tz"] == ["bounce"]


def test_add_invalid_shows_error(client, engine):
    r = client.post("/suppressions", headers=SAME, data={"value": "https://www.spa.co.tz/"})
    assert r.status_code == 400 and "not a web address" in r.text
    r = client.post("/suppressions", headers=SAME, data={"value": "a@b.co.tz", "reason": "x"})
    assert r.status_code == 400 and "Unknown reason" in r.text
    assert entries(engine) == []


def test_remove_on_list_page(client, engine):
    with Session(engine) as s:
        entry, _ = add_suppression(s, "a@b.co.tz", "manual")
    r = client.post(f"/suppressions/{entry.id}/delete", headers=SAME)
    assert r.status_code == 303 and r.headers["location"] == "/suppressions?removed=a%40b.co.tz"
    assert "Removed a@b.co.tz. It can be emailed again." in client.get(r.headers["location"]).text
    assert entries(engine) == []
    assert client.post(f"/suppressions/{entry.id}/delete", headers=SAME).status_code == 404


def test_flash_values_are_escaped(client):
    html = client.get("/suppressions", params={"added": "<b>x</b>"}).text
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html


def test_cross_origin_posts_refused(client, engine, found):
    with Session(engine) as s:
        entry, _ = add_suppression(s, "keep@b.co.tz", "manual")
    assert client.post(f"/leads/{found}/suppress", headers=EVIL,
                       data={"address": "a@b.co.tz"}).status_code == 403
    assert client.post("/suppressions", headers=EVIL,
                       data={"value": "c.co.tz"}).status_code == 403
    assert client.post(f"/suppressions/{entry.id}/delete", headers=EVIL).status_code == 403
    assert [e.value for e in entries(engine)] == ["keep@b.co.tz"]


def test_status_and_score_unchanged(client, engine, found):
    def snapshot():
        with Session(engine) as s:
            review = s.exec(select(LeadReview).where(LeadReview.company_id == found)).one()
            score = s.exec(select(LeadScore).where(LeadScore.company_id == found)).one()
            return review.status, score.score, len(s.exec(select(ContactEmail)).all())

    before = snapshot()
    client.post(f"/leads/{found}/suppress", headers=SAME, data={"address": "info@slow.co.tz"})
    [entry] = entries(engine)
    client.post(f"/suppressions/{entry.id}/delete", headers=SAME)
    assert snapshot() == before
