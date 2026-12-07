"""Review decisions per lead: status, note and an optional edited draft (research R2)."""

from collections.abc import Iterable

from sqlmodel import Session, col, select

from friction.models import Company, LeadReview, Signal, utcnow
from friction.scoring.drafts import outreach_draft

STATUSES = ("new", "to_contact", "contacted", "rejected")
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


def status_of(review: LeadReview | None) -> str:
    return review.status if review is not None else "new"


def effective_draft(company: Company, signals: Iterable[Signal],
                    review: LeadReview | None) -> str:
    if review is not None and review.draft:
        return review.draft
    return outreach_draft(company, signals)
