import csv
import io
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from friction.config import Settings
from friction.models import Audit, Company, DomAudit, LeadReview, Run, Signal, utcnow
from friction.review.service import save_draft, set_review
from friction.scoring.export import COLUMNS
from friction.scoring.service import ranked_leads, run_scoring

from .test_scoring import seed

SAME = {"Origin": "http://testserver"}
EVIL = {"Origin": "http://evil.example"}


@pytest.fixture
def shots(tmp_path):
    d = tmp_path / "screenshots"
    d.mkdir()
    return d


@pytest.fixture
def client(engine, shots):
    from friction.web.app import create_app
    settings = Settings(FRICTION_SCREENSHOT_DIR=str(shots))
    return TestClient(create_app(engine, settings), follow_redirects=False)


@pytest.fixture
def leads(engine):
    """Three scored leads: Slow (13), Booking (6), Chat (5)."""
    ids = {
        "slow": seed(engine, "Slow", [("slow_mobile", 8), ("no_whatsapp", 5)]),
        "booking": seed(engine, "Booking", [("no_contact_or_booking", 5),
                                            ("no_online_booking", 6)]),
        "chat": seed(engine, "Chat", [("no_whatsapp", 5)]),
    }
    with Session(engine) as s:
        sig = s.exec(select(Signal).where(Signal.company_id == ids["slow"],
                                          Signal.code == "slow_mobile")).one()
        sig.evidence = {"url": "https://slow.co.tz/", "seconds": 9.4}
        s.add(sig)
        s.commit()
    run_scoring(engine)
    return ids


def add_dom(engine, company_id, screenshot_path, *, booking="calendly", age=0):
    with Session(engine) as s:
        audit = s.exec(select(Audit).where(Audit.company_id == company_id)).first()
        s.add(DomAudit(company_id=company_id, basic_audit_id=audit.id,
                       requested_url="https://x.co.tz/", stack=["WordPress"],
                       booking_provider=booking, has_whatsapp=False,
                       screenshot_path=screenshot_path,
                       audited_at=utcnow() - timedelta(days=age)))
        s.commit()


def names(html: str, wanted) -> list[str]:
    return sorted((n for n in wanted if f">{n}</a>" in html), key=html.index)


def read_csv(body: bytes) -> list[dict]:
    rows = list(csv.reader(io.StringIO(body.decode("utf-8-sig"), newline="")))
    assert rows[0] == COLUMNS
    return [dict(zip(COLUMNS, r)) for r in rows[1:]]


# --- US1: list and detail ------------------------------------------------------------------------

def test_list_matches_ranking(client, engine, leads):
    html = client.get("/").text
    with Session(engine) as s:
        expected = [lead.company.name for lead in ranked_leads(s)]
    assert expected == ["Slow", "Booking", "Chat"]
    assert names(html, expected) == expected
    assert "3 lead(s)" in html


def test_list_filters(client, engine, leads):
    assert names(client.get("/?min_score=6").text, ["Slow", "Booking", "Chat"]) == \
        ["Slow", "Booking"]
    assert names(client.get("/?code=no_whatsapp").text, ["Slow", "Booking", "Chat"]) == \
        ["Slow", "Chat"]
    with Session(engine) as s:
        set_review(s, leads["chat"], "to_contact")
    html = client.get("/?status=to_contact").text
    assert names(html, ["Slow", "Booking", "Chat"]) == ["Chat"]
    assert '<option value="to_contact" selected>' in html
    assert names(client.get("/?status=new&code=").text, ["Slow", "Booking", "Chat"]) == \
        ["Slow", "Booking"]
    assert client.get("/?status=maybe").status_code == 422
    assert client.get("/?min_score=0").status_code == 422


def test_empty_list_message(client):
    html = client.get("/").text
    assert "No scored leads" in html and "Re-score" in html


def test_detail_shows_evidence_dom_and_draft(client, engine, leads, shots):
    shot = shots / "slow.png"
    shot.write_bytes(b"\x89PNG fake")
    add_dom(engine, leads["slow"], str(shot))
    html = client.get(f"/leads/{leads['slow']}").text
    assert "slow_mobile" in html and "9.4" in html and "https://slow.co.tz/" in html
    assert "calendly" in html and "WordPress" in html
    assert f'src="/screenshots/{leads["slow"]}"' in html
    assert "Hello Slow team," in html
    assert '<option value="new" selected>' in html


def test_detail_without_dom_audit(client, leads):
    html = client.get(f"/leads/{leads['chat']}").text
    assert "No screenshot" in html and "/screenshots/" not in html


def test_unknown_lead_is_404(client):
    r = client.get("/leads/999")
    assert r.status_code == 404 and "Not found" in r.text


def test_html_in_stored_text_is_escaped(client, engine):
    with Session(engine) as s:
        c = Company(place_id="x", name="<script>alert(1)</script>",
                    website="javascript:alert(1)")
        s.add(c)
        s.commit()
        cid = c.id
    html = client.get(f"/leads/{cid}").text
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert 'href="javascript:' not in html


def test_screenshot_served_only_from_inside_dir(client, engine, leads, shots, tmp_path):
    shot = shots / "slow.png"
    shot.write_bytes(b"\x89PNG fake")
    add_dom(engine, leads["slow"], str(shot))
    r = client.get(f"/screenshots/{leads['slow']}")
    assert r.status_code == 200 and r.content == b"\x89PNG fake"

    secret = tmp_path / "secret.png"
    secret.write_bytes(b"secret")
    add_dom(engine, leads["booking"], str(shots / ".." / "secret.png"))
    assert client.get(f"/screenshots/{leads['booking']}").status_code == 404

    add_dom(engine, leads["chat"], str(shots / "missing.png"))
    assert client.get(f"/screenshots/{leads['chat']}").status_code == 404
    assert client.get("/screenshots/999").status_code == 404


def test_rescore_button_records_run(client, engine, leads):
    r = client.post("/score", headers=SAME)
    assert r.status_code == 303 and r.headers["location"] == "/"
    with Session(engine) as s:
        assert s.exec(select(Run).where(Run.stage == "score")).all()[-1].status == "success"


def test_cross_origin_post_is_refused(client, engine, leads):
    with Session(engine) as s:
        before = len(s.exec(select(Run)).all())
    assert client.post("/score", headers=EVIL).status_code == 403
    assert client.post("/score", headers={"Referer": "http://evil.example/x"}).status_code == 403
    r = client.post(f"/leads/{leads['chat']}/review", data={"status": "rejected"}, headers=EVIL)
    assert r.status_code == 403
    with Session(engine) as s:
        assert len(s.exec(select(Run)).all()) == before
        assert s.exec(select(LeadReview)).all() == []
    assert client.post("/score",
                       headers={"Referer": "http://testserver/leads/1"}).status_code == 303


# --- US2: review status and note -----------------------------------------------------------------

def test_save_review(client, engine, leads):
    cid = leads["booking"]
    r = client.post(f"/leads/{cid}/review", data={"status": "to_contact", "note": "call Monday"},
                    headers=SAME)
    assert r.status_code == 303 and r.headers["location"] == f"/leads/{cid}"
    html = client.get(f"/leads/{cid}").text
    assert '<option value="to_contact" selected>' in html and "call Monday" in html
    assert 'status-to_contact">to_contact' in client.get("/").text
    client.post("/score", headers=SAME)
    with Session(engine) as s:
        review = s.exec(select(LeadReview)).one()
    assert (review.status, review.note) == ("to_contact", "call Monday")


@pytest.mark.parametrize("data", [{"status": "maybe"}, {"note": "x"},
                                  {"status": "rejected", "note": "x" * 10_001}])
def test_invalid_review_is_refused(client, engine, leads, data):
    r = client.post(f"/leads/{leads['chat']}/review", data=data, headers=SAME)
    assert r.status_code in (400, 422)
    with Session(engine) as s:
        assert s.exec(select(LeadReview)).all() == []


def test_review_unknown_lead_is_404(client):
    assert client.post("/leads/999/review", data={"status": "new"}).status_code == 404
    assert client.post("/leads/999/draft", data={"draft": "x"}).status_code == 404


# --- US3: draft editing and CSV download ---------------------------------------------------------

def test_edit_and_reset_draft(client, engine, leads):
    cid = leads["chat"]
    r = client.post(f"/leads/{cid}/draft", data={"draft": "Hi Chat, my own words."},
                    headers=SAME)
    assert r.status_code == 303
    html = client.get(f"/leads/{cid}").text
    assert ">Hi Chat, my own words.</textarea>" in html
    assert "Generated draft" in html and "Hello Chat team," in html
    client.post(f"/leads/{cid}/draft", data={"draft": "  "}, headers=SAME)
    html = client.get(f"/leads/{cid}").text
    assert "Hello Chat team," in html and "Generated draft" not in html
    assert client.post(f"/leads/{cid}/draft", data={"draft": "x" * 10_001},
                       headers=SAME).status_code == 400


def test_download_csv(client, engine, leads):
    with Session(engine) as s:
        save_draft(s, leads["chat"], "=Edited draft for Chat")
        set_review(s, leads["chat"], "contacted", "sent on WhatsApp")
        set_review(s, leads["booking"], "rejected", "not a fit")
    r = client.get("/export.csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"].startswith('attachment; filename="leads-')
    assert r.content.startswith(b"\xef\xbb\xbf")
    rows = read_csv(r.content)
    assert [(x["rank"], x["name"]) for x in rows] == [("1", "Slow"), ("2", "Chat")]
    assert (rows[0]["status"], rows[0]["note"]) == ("new", "")
    assert rows[0]["draft"].startswith("Hello Slow team,")
    assert rows[1]["draft"] == "'=Edited draft for Chat"
    assert (rows[1]["status"], rows[1]["note"]) == ("contacted", "sent on WhatsApp")
    with Session(engine) as s:
        run = s.exec(select(Run).where(Run.stage == "export")).one()
    assert (run.query, run.status, run.found, run.skipped) == ("download", "success", 2, 0)


def test_download_limit_and_min_score(client, leads):
    assert [x["name"] for x in read_csv(client.get("/export.csv?limit=1").content)] == ["Slow"]
    assert [x["name"] for x in read_csv(client.get("/export.csv?min_score=6").content)] == \
        ["Slow", "Booking"]
    assert client.get("/export.csv?limit=0").status_code == 422


def test_search_filter_merges_case(engine, client):
    from friction.models import Company

    ids = {n: seed(engine, n, [("slow_mobile", 8)]) for n in ("Clinic1", "Clinic2", "Spa")}
    with Session(engine) as s:
        for name, query in (("Clinic1", "clinic in Dar es Salaam"),
                            ("Clinic2", "clinic in Dar es salaam"), ("Spa", "spa in Arusha")):
            c = s.get(Company, ids[name])
            c.source_query = query
            s.add(c)
        s.commit()
    run_scoring(engine)
    page = client.get("/").text
    assert "clinic in dar es salaam (2)" in page and "spa in arusha (1)" in page
    page = client.get("/", params={"search": "Clinic in Dar es Salaam"}).text
    assert "Clinic1" in page and "Clinic2" in page and ">Spa<" not in page
    assert '<option value="clinic in dar es salaam" selected>' in page
