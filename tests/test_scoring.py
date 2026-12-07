from sqlmodel import Session, select

from friction.models import Audit, Company, LeadScore, Run, Signal
from friction.scoring.score import score_signals
from friction.scoring.service import ranked_leads, run_scoring


def sig(code, severity, **evidence):
    return Signal(company_id=0, audit_id=0, code=code, severity=severity,
                  evidence=evidence or {"url": "https://x.co.tz/"})


def seed(engine, name, signals=(), *, review_count=10, business_status=None) -> int:
    """A company with an audit and the given (code, severity) signals."""
    with Session(engine) as s:
        c = Company(place_id=name, name=name, website=f"https://{name.lower()}.co.tz/",
                    review_count=review_count, business_status=business_status)
        s.add(c)
        s.flush()
        a = Audit(company_id=c.id, requested_url=c.website)
        s.add(a)
        s.flush()
        for code, severity in signals:
            s.add(Signal(company_id=c.id, audit_id=a.id, code=code, severity=severity,
                         evidence={"url": c.website}))
        s.commit()
        return c.id


def scores(engine) -> dict[int, tuple[int, list[str]]]:
    with Session(engine) as s:
        return {r.company_id: (r.score, r.codes) for r in s.exec(select(LeadScore)).all()}


# --- score_signals (pure) ---------------------------------------------------------------------

def test_sum_of_severities_in_draft_order():
    scored = score_signals([sig("no_whatsapp", 5), sig("slow_mobile", 7),
                            sig("no_mobile_viewport", 5)])
    assert scored.score == 17
    assert scored.codes == ["slow_mobile", "no_mobile_viewport", "no_whatsapp"]


def test_overlap_counts_booking_once_at_higher_severity():
    scored = score_signals([sig("no_contact_or_booking", 5), sig("no_online_booking", 6),
                            sig("no_whatsapp", 5)])
    assert scored.score == 11
    assert scored.codes == ["no_online_booking", "no_whatsapp"]


def test_overlap_alone_is_kept():
    assert score_signals([sig("no_contact_or_booking", 5)]).codes == ["no_contact_or_booking"]


def test_no_signals_scores_zero():
    scored = score_signals([])
    assert (scored.score, scored.codes) == (0, [])


# --- run_scoring / ranked_leads ----------------------------------------------------------------

def test_scores_are_stored_and_ranked(engine):
    bare = seed(engine, "Bare", [("no_website", 9)], review_count=5)
    slow = seed(engine, "Slow", [("slow_mobile", 8), ("no_online_booking", 6),
                                 ("no_contact_or_booking", 5)])
    none = seed(engine, "Fine")
    run = run_scoring(engine)

    assert scores(engine) == {bare: (9, ["no_website"]),
                              slow: (14, ["slow_mobile", "no_online_booking"]),
                              none: (0, [])}
    assert (run.stage, run.status, run.found, run.new, run.updated, run.skipped) == \
        ("score", "success", 3, 2, 3, 0)
    with Session(engine) as s:
        leads = ranked_leads(s)
        assert [(lead.rank, lead.company.name, lead.lead_score.score) for lead in leads] == \
            [(1, "Slow", 14), (2, "Bare", 9)]
        assert [x.code for x in leads[0].signals] == ["slow_mobile", "no_online_booking"]


def test_ties_break_by_reviews_then_id(engine):
    a = seed(engine, "A", [("no_whatsapp", 5)], review_count=10)
    b = seed(engine, "B", [("no_whatsapp", 5)], review_count=99)
    c = seed(engine, "C", [("no_whatsapp", 5)], review_count=10)
    run_scoring(engine)
    with Session(engine) as s:
        assert [x.company.id for x in ranked_leads(s)] == [b, a, c]


def test_min_score_and_limit(engine):
    seed(engine, "Low", [("no_https_redirect", 4)])
    seed(engine, "High", [("no_website", 9)])
    seed(engine, "Mid", [("no_whatsapp", 5), ("no_https_redirect", 4)])
    run_scoring(engine)
    with Session(engine) as s:
        assert [x.company.name for x in ranked_leads(s, min_score=5)] == ["High", "Mid"]
        assert [x.company.name for x in ranked_leads(s, limit=1)] == ["High"]


def test_closed_company_is_not_scored_and_old_row_removed(engine):
    cid = seed(engine, "Closing", [("no_website", 9)])
    run_scoring(engine)
    assert cid in scores(engine)
    with Session(engine) as s:
        c = s.get(Company, cid)
        c.business_status = "CLOSED_PERMANENTLY"
        s.add(c)
        s.commit()
    run = run_scoring(engine)
    assert cid not in scores(engine)
    assert (run.found, run.skipped) == (0, 1)
    with Session(engine) as s:
        assert ranked_leads(s) == []


def test_company_option_touches_one_row(engine):
    a = seed(engine, "A", [("no_website", 9)])
    b = seed(engine, "B", [("no_whatsapp", 5)])
    run = run_scoring(engine, company_id=b)
    assert scores(engine) == {b: (5, ["no_whatsapp"])}
    assert (run.query, run.found) == ("company #%d" % b, 1)
    assert a not in scores(engine)


# --- US3: re-runs ----------------------------------------------------------------------------

def test_rescoring_keeps_one_row_and_follows_signals(engine):
    cid = seed(engine, "A", [("no_whatsapp", 5), ("slow_mobile", 7)])
    run_scoring(engine)
    second = run_scoring(engine)
    assert second.updated == 0  # unchanged scores
    with Session(engine) as s:
        assert len(s.exec(select(LeadScore)).all()) == 1
        s.delete(s.exec(select(Signal).where(Signal.code == "slow_mobile")).one())
        s.commit()
    third = run_scoring(engine)
    assert scores(engine) == {cid: (5, ["no_whatsapp"])}
    assert third.updated == 1
    with Session(engine) as s:
        for x in s.exec(select(Signal)).all():
            s.delete(x)
        s.commit()
    run_scoring(engine)
    assert scores(engine) == {cid: (0, [])}
    with Session(engine) as s:
        assert ranked_leads(s) == []
        runs = s.exec(select(Run).where(Run.stage == "score")).all()
        assert [r.status for r in runs] == ["success"] * 4
