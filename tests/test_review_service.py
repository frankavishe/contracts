import pytest
from sqlmodel import Session, select

from friction.models import LeadReview
from friction.review.service import (MAX_TEXT, effective_draft, get_review, get_reviews,
                                     save_draft, set_review, status_of)
from friction.scoring.service import count_leads, ranked_leads, run_scoring

from .test_scoring import seed


def reviews(engine) -> list[LeadReview]:
    with Session(engine) as s:
        return s.exec(select(LeadReview)).all()


def test_no_review_means_new(engine):
    cid = seed(engine, "A", [("no_whatsapp", 5)])
    with Session(engine) as s:
        assert get_review(s, cid) is None
        assert status_of(None) == "new"
        assert get_reviews(s, [cid]) == {} and get_reviews(s, []) == {}


def test_set_review_creates_then_updates_one_row(engine):
    cid = seed(engine, "A", [("no_whatsapp", 5)])
    with Session(engine) as s:
        first = set_review(s, cid, "to_contact", "  call Monday ")
        assert (first.status, first.note) == ("to_contact", "call Monday")
        stamp = first.updated_at
        second = set_review(s, cid, "contacted", "")
        assert (second.status, second.note) == ("contacted", None)
        assert second.updated_at >= stamp
        assert set(get_reviews(s, [cid])) == {cid}
    assert len(reviews(engine)) == 1


@pytest.mark.parametrize("status,note", [("maybe", "x"), ("NEW", None),
                                         ("rejected", "x" * (MAX_TEXT + 1))])
def test_invalid_review_stores_nothing(engine, status, note):
    cid = seed(engine, "A", [("no_whatsapp", 5)])
    with Session(engine) as s, pytest.raises(ValueError):
        set_review(s, cid, status, note)
    assert reviews(engine) == []


def test_save_draft_and_reset(engine):
    cid = seed(engine, "A", [("no_whatsapp", 5)])
    with Session(engine) as s:
        assert save_draft(s, cid, "Hi A,\nmy own text").draft == "Hi A,\nmy own text"
        assert get_review(s, cid).status == "new"
        assert save_draft(s, cid, "   \n").draft is None
        with pytest.raises(ValueError):
            save_draft(s, cid, "x" * (MAX_TEXT + 1))
        assert get_review(s, cid).draft is None


def test_effective_draft_prefers_edit(engine):
    cid = seed(engine, "A", [("no_whatsapp", 5)])
    run_scoring(engine)
    with Session(engine) as s:
        lead = ranked_leads(s)[0]
        generated = effective_draft(lead.company, lead.signals, None)
        assert generated.startswith("Hello A team,")
        assert effective_draft(lead.company, lead.signals, LeadReview(company_id=cid)) == generated
        edited = LeadReview(company_id=cid, draft="Mine")
        assert effective_draft(lead.company, lead.signals, edited) == "Mine"


def test_rescoring_keeps_reviews(engine):
    cid = seed(engine, "A", [("no_whatsapp", 5)])
    run_scoring(engine)
    with Session(engine) as s:
        set_review(s, cid, "rejected", "not a fit")
        save_draft(s, cid, "edited")
    run_scoring(engine)
    [r] = reviews(engine)
    assert (r.status, r.note, r.draft) == ("rejected", "not a fit", "edited")


def test_ranked_leads_filters(engine):
    a = seed(engine, "A", [("slow_mobile", 8)])
    b = seed(engine, "B", [("no_contact_or_booking", 5), ("no_online_booking", 6)])
    c = seed(engine, "C", [("no_whatsapp", 5)])
    run_scoring(engine)
    with Session(engine) as s:
        set_review(s, b, "to_contact")
        set_review(s, c, "rejected")

        def ids(**kw):
            return [lead.company.id for lead in ranked_leads(s, **kw)]

        assert ids() == [a, b, c]
        assert ids(code="slow_mobile") == [a]
        # overlapped away by the scoring rule, but still a stored signal
        assert ids(code="no_contact_or_booking") == [b]
        assert ids(code="nope") == []
        assert ids(statuses=["new"]) == [a]
        assert ids(statuses=["to_contact", "rejected"]) == [b, c]
        assert ids(exclude_statuses=["rejected"]) == [a, b]
        assert [lead.rank for lead in ranked_leads(s, exclude_statuses=["new"])] == [1, 2]
        assert count_leads(s, exclude_statuses=["rejected"]) == 2
        assert count_leads(s, code="no_whatsapp", statuses=["rejected"]) == 1


# --- Phase 6: replied, set_status, lead_draft --------------------------------------------------

def test_replied_status_and_filter(engine):
    from friction.review.service import STATUSES
    a = seed(engine, "A", [("no_whatsapp", 5)])
    seed(engine, "B", [("no_whatsapp", 5)])
    run_scoring(engine)
    assert "replied" in STATUSES
    with Session(engine) as s:
        set_review(s, a, "replied")
        assert [lead.company.id for lead in ranked_leads(s, statuses=["replied"])] == [a]
        assert count_leads(s, statuses=["replied"]) == 1


def test_set_status_keeps_note_and_draft(engine):
    from friction.review.service import set_status
    cid = seed(engine, "A", [("no_whatsapp", 5)])
    with Session(engine) as s:
        set_review(s, cid, "to_contact", "call Monday")
        save_draft(s, cid, "My text")
        review = set_status(s, cid, "contacted")
        assert (review.status, review.note, review.draft) == ("contacted", "call Monday",
                                                              "My text")
        with pytest.raises(ValueError):
            set_status(s, cid, "bogus")
        assert get_review(s, cid).status == "contacted"


def test_lead_draft_matches_scored_order_and_prefers_edit(engine):
    from friction.models import Company
    from friction.review.service import lead_draft, scored_signals
    from friction.scoring.drafts import outreach_draft
    cid = seed(engine, "A", [("no_whatsapp", 5), ("slow_mobile", 8)])
    with Session(engine) as s:
        company = s.get(Company, cid)
        assert scored_signals(s, cid) == []  # not scored yet
    run_scoring(engine)
    with Session(engine) as s:
        company = s.get(Company, cid)
        scored = scored_signals(s, cid)
        assert [sig.code for sig in scored] == ["slow_mobile", "no_whatsapp"]
        assert lead_draft(s, company) == outreach_draft(company, scored)
        save_draft(s, cid, "Edited")
        assert lead_draft(s, company) == "Edited"
