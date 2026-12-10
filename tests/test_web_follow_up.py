"""Dashboard follow-up routes (contracts/http.md, spec 010). FakeSender only."""

import re
import smtplib

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from friction.models import LeadReview, OutreachMessage, Run
from friction.review.service import get_review

from .fakes import FakeSender, smtp_settings
from .test_follow_up import FIRST_ID, TO, add_inbox, make_lead
from .test_web import EVIL, SAME


@pytest.fixture
def sender():
    return FakeSender()


def make_client(engine, settings, sender):
    from friction.web.app import create_app
    return TestClient(create_app(engine, settings, sender=sender), follow_redirects=False)


@pytest.fixture
def lead(engine):
    return make_lead(engine)


@pytest.fixture
def client(engine, tmp_path, sender):
    return make_client(engine, smtp_settings(tmp_path), sender)


def hidden(html: str) -> dict:
    return dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', html))


def confirm(client, cid, headers=SAME, **overrides):
    page = client.get(f"/leads/{cid}/follow-up")
    assert page.status_code == 200, page.text
    return client.post(f"/leads/{cid}/follow-up", data=hidden(page.text) | overrides,
                       headers=headers)


def follow_ups(engine):
    with Session(engine) as s:
        return s.exec(select(OutreachMessage)
                      .where(OutreachMessage.kind == "follow_up")).all()


def test_follow_ups_page_lists_due_leads(client, lead):
    page = client.get("/follow-ups")
    assert page.status_code == 200
    assert 'href="/follow-ups"' in page.text  # nav link
    assert f'href="/leads/{lead}#follow-up">Slow</a>' in page.text and TO in page.text
    assert "0 / 1" in page.text


def test_follow_ups_page_empty_and_off(engine, client, tmp_path, sender, lead):
    add_inbox(engine, lead, "reply")
    assert "No leads are due for a follow-up." in client.get("/follow-ups").text
    off = make_client(engine, smtp_settings(tmp_path, FRICTION_MAX_FOLLOW_UPS=0), sender)
    assert "Follow-ups are turned off" in off.get("/follow-ups").text


def test_lead_page_section_due_and_not_due(engine, client, lead):
    page = client.get(f"/leads/{lead}").text
    assert 'id="follow-up"' in page and "Due since " in page
    assert 'value="Re: A quick note about Slow"' in page
    assert "I wrote to you on " in page
    add_inbox(engine, lead, "opt_out")
    page = client.get(f"/leads/{lead}").text
    assert "An opt-out was received on " in page
    assert re.search(r'action="/leads/\d+/follow-up">\s*<fieldset disabled>', page)


def test_confirm_page_shows_exact_message(client, lead):
    page = client.get(f"/leads/{lead}/follow-up")
    assert page.status_code == 200
    assert "Nothing has been sent yet." in page.text and "&lt;first-1@example.com&gt;" in page.text
    assert "Re: A quick note about Slow" in page.text


def test_confirm_sends_threaded_and_redirects(engine, client, sender, lead):
    response = confirm(client, lead)
    assert response.status_code == 303
    assert response.headers["location"] == f"/leads/{lead}?followed=1#follow-up"
    [msg] = sender.sent
    assert msg["In-Reply-To"] == FIRST_ID and msg["To"] == TO
    [fu] = follow_ups(engine)
    assert fu.status == "sent"
    with Session(engine) as s:
        assert s.exec(select(LeadReview)).one().status == "contacted"
    page = client.get(f"/leads/{lead}?followed=1").text
    assert "Follow-up sent." in page and '<span class="status">follow-up</span>' in page
    assert "The follow-up limit (1) for this lead is reached." in page
    # a repeated confirm is refused
    again = client.post(f"/leads/{lead}/follow-up", data={"subject": "x", "digest": "y"},
                        headers=SAME)
    assert again.status_code == 409 and len(sender.sent) == 1


def test_failed_send_shows_error(engine, client, sender, lead):
    sender.fail = smtplib.SMTPServerDisconnected("gone")
    response = confirm(client, lead)
    assert response.headers["location"] == f"/leads/{lead}?failed=1#follow-up"
    page = client.get(f"/leads/{lead}?failed=1").text
    assert page.count("Sending failed: SMTPServerDisconnected: gone") == 1


def test_cross_origin_refused(engine, client, sender, lead):
    response = confirm(client, lead, headers=EVIL)
    assert response.status_code == 403
    assert sender.sent == [] and follow_ups(engine) == []
    with Session(engine) as s:
        assert [r for r in s.exec(select(Run)).all() if r.stage == "follow_up"] == []
    draft = client.post(f"/leads/{lead}/follow-up-draft", data={"draft": "x"}, headers=EVIL)
    assert draft.status_code == 403


def test_not_due_refused(engine, client, sender, lead):
    add_inbox(engine, lead, "bounce")
    assert client.get(f"/leads/{lead}/follow-up").status_code == 409
    response = client.post(f"/leads/{lead}/follow-up", data={"subject": "", "digest": ""},
                           headers=SAME)
    assert response.status_code == 409 and "A bounce was received" in response.text
    assert sender.sent == [] and follow_ups(engine) == []


def test_smtp_missing_disables_and_refuses(engine, tmp_path, sender, lead):
    client = make_client(engine, smtp_settings(tmp_path, SMTP_HOST=""), sender)
    page = client.get(f"/leads/{lead}").text
    assert re.search(r'action="/leads/\d+/follow-up">\s*<fieldset disabled>', page)
    assert client.get(f"/leads/{lead}/follow-up").status_code == 400


def test_save_and_restore_follow_up_draft(engine, client, lead):
    with Session(engine) as s:
        first_draft = get_review(s, lead).draft
    response = client.post(f"/leads/{lead}/follow-up-draft",
                           data={"draft": "Any news?"}, headers=SAME)
    assert response.status_code == 303
    assert response.headers["location"] == f"/leads/{lead}#follow-up"
    page = client.get(f"/leads/{lead}/follow-up").text
    assert "Any news?" in page
    with Session(engine) as s:
        review = get_review(s, lead)
        assert review.follow_up_draft == "Any news?" and review.draft == first_draft
    assert "Generated follow-up" in client.get(f"/leads/{lead}").text
    client.post(f"/leads/{lead}/follow-up-draft", data={"draft": ""}, headers=SAME)
    with Session(engine) as s:
        assert get_review(s, lead).follow_up_draft is None
    assert client.post("/leads/999/follow-up-draft", data={"draft": "x"},
                       headers=SAME).status_code == 404
    too_long = client.post(f"/leads/{lead}/follow-up-draft", data={"draft": "x" * 10_001},
                           headers=SAME)
    assert too_long.status_code == 400
