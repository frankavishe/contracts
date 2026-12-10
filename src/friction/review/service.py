"""Review decisions per lead: status, note and an optional edited draft (research R2)."""

from collections.abc import Iterable
from datetime import date

from sqlmodel import Session, col, select

from friction.models import Company, LeadReview, LeadScore, Signal, utcnow
from friction.scoring.drafts import follow_up_draft, outreach_draft

STATUSES = ("new", "to_contact", "contacted", "replied", "rejected")
MAX_TEXT = 10_000


def get_review(session: Session, company_id: int) -> LeadReview | None:
    return session.exec(select(LeadReview).where(LeadReview.company_id == company_id)).first()


def get_reviews(session: Session, ids: Iterable[int]) -> dict[int, LeadReview]:
    ids = list(ids)
    if not ids:
        return {}
    rows = session.exec(select(LeadReview).where(col(LeadReview.company_id).in_(ids))).all()
    return {r.company_id: r for r in rows}


def _check_length(text: str, what: str) -> None:
    if len(text) > MAX_TEXT:
        raise ValueError(f"{what} is longer than {MAX_TEXT} characters")


def _upsert(session: Session, company_id: int) -> LeadReview:
    return get_review(session, company_id) or LeadReview(company_id=company_id)


def set_review(session: Session, company_id: int, status: str,
               note: str | None = None) -> LeadReview:
    """Store the status and note. Raises ValueError (nothing stored) for bad input."""
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    note = (note or "").strip()
    _check_length(note, "note")
    review = _upsert(session, company_id)
    review.status, review.note, review.updated_at = status, note or None, utcnow()
    session.add(review)
    session.commit()
    session.refresh(review)
    return review


def save_draft(session: Session, company_id: int, text: str | None) -> LeadReview:
    """Store an edited draft; a blank one restores the generated draft."""
    text = text or ""
    _check_length(text, "draft")
    review = _upsert(session, company_id)
    review.draft = text if text.strip() else None
    review.updated_at = utcnow()
    session.add(review)
    session.commit()
    session.refresh(review)
    return review


def save_follow_up_draft(session: Session, company_id: int, text: str | None) -> LeadReview:
    """Store an edited follow-up draft; a blank one restores the generated follow-up draft."""
    text = text or ""
    _check_length(text, "follow-up draft")
    review = _upsert(session, company_id)
    review.follow_up_draft = text if text.strip() else None
    review.updated_at = utcnow()
    session.add(review)
    session.commit()
    session.refresh(review)
    return review


def set_status(session: Session, company_id: int, status: str) -> LeadReview:
    """Change only the status; the note and the draft are kept."""
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    review = _upsert(session, company_id)
    review.status, review.updated_at = status, utcnow()
    session.add(review)
    session.commit()
    session.refresh(review)
    return review


def status_of(review: LeadReview | None) -> str:
    return review.status if review is not None else "new"


def effective_draft(company: Company, signals: Iterable[Signal],
                    review: LeadReview | None) -> str:
    if review is not None and review.draft:
        return review.draft
    return outreach_draft(company, signals)


def scored_signals(session: Session, company_id: int) -> list[Signal]:
    """The lead's signals in its `LeadScore.codes` order (the draft order); none if unscored."""
    lead_score = session.exec(select(LeadScore)
                              .where(LeadScore.company_id == company_id)).first()
    if lead_score is None:
        return []
    by_code = {s.code: s for s in session.exec(select(Signal)
                                               .where(Signal.company_id == company_id)).all()}
    return [by_code[k] for k in lead_score.codes if k in by_code]


def lead_draft(session: Session, company: Company) -> str:
    """The draft shown on the lead page and used for sending (research R9)."""
    return effective_draft(company, scored_signals(session, company.id),
                           get_review(session, company.id))


def generated_follow_up(session: Session, company: Company, sent_on: date) -> str:
    return follow_up_draft(company, scored_signals(session, company.id), sent_on)


def lead_follow_up_draft(session: Session, company: Company, sent_on: date) -> str:
    """The follow-up text shown on the lead page and used for sending (phase 10)."""
    review = get_review(session, company.id)
    if review is not None and review.follow_up_draft:
        return review.follow_up_draft
    return generated_follow_up(session, company, sent_on)
