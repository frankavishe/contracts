from datetime import UTC, datetime

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class Company(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    place_id: str = Field(index=True, unique=True)
    name: str
    address: str | None = None
    category: str | None = None
    phone: str | None = None
    website: str | None = None
    rating: float | None = None
    review_count: int = 0
    maps_url: str | None = None
    business_status: str | None = None
    lat: float | None = None
    lng: float | None = None
    source_query: str | None = None
    first_seen_at: datetime = Field(default_factory=utcnow)
    last_seen_at: datetime = Field(default_factory=utcnow)


class Run(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    stage: str
    query: str | None = None
    location: str | None = None
    started_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None
    found: int = 0
    new: int = 0
    updated: int = 0
    skipped: int = 0
    status: str = "running"
    error: str | None = None


class Audit(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    run_id: int | None = Field(default=None, foreign_key="run.id")
    audited_at: datetime = Field(default_factory=utcnow, index=True)
    requested_url: str | None = None
    final_url: str | None = None
    http_status: int | None = None
    error: str | None = None


class Signal(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("company_id", "code"),)

    id: int | None = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    audit_id: int = Field(foreign_key="audit.id")
    code: str = Field(index=True)
    severity: int = Field(ge=1, le=10)
    evidence: dict = Field(sa_column=Column(JSON, nullable=False))
    detected_at: datetime = Field(default_factory=utcnow)


class DomAudit(SQLModel, table=True):
    __tablename__ = "dom_audit"

    id: int | None = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    run_id: int | None = Field(default=None, foreign_key="run.id")
    basic_audit_id: int = Field(foreign_key="audit.id")
    audited_at: datetime = Field(default_factory=utcnow, index=True)
    requested_url: str
    final_url: str | None = None
    http_status: int | None = None
    stack: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    booking_provider: str | None = None  # provider name, "generic", or None = none found
    has_whatsapp: bool | None = None  # None when the page was not checked
    screenshot_path: str | None = None
    error: str | None = None


class LeadScore(SQLModel, table=True):
    __tablename__ = "lead_score"

    id: int | None = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True, unique=True)
    run_id: int | None = Field(default=None, foreign_key="run.id")
    score: int = Field(default=0, ge=0)
    codes: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    scored_at: datetime = Field(default_factory=utcnow, index=True)


class LeadReview(SQLModel, table=True):
    """The user's decision about one company (phase 5). Never touched by scoring."""

    __tablename__ = "lead_review"

    id: int | None = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True, unique=True)
    status: str = Field(default="new")  # new | to_contact | contacted | replied | rejected
    note: str | None = None
    draft: str | None = None  # user-edited draft; None = use the generated one
    # Phase 10: user-edited follow-up text; None = use the generated one.
    follow_up_draft: str | None = None
    updated_at: datetime = Field(default_factory=utcnow)


class OutreachMessage(SQLModel, table=True):
    """One confirmed send attempt for one lead (phase 6). Never updated or deleted."""

    __tablename__ = "outreach_message"

    id: int | None = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    run_id: int | None = Field(default=None, foreign_key="run.id")
    recipient: str
    subject: str  # 1–200 characters, no line breaks
    body: str  # the exact text sent, signature and opt-out included
    sent_at: datetime = Field(default_factory=utcnow, index=True)
    status: str  # sent | failed
    error: str | None = None  # scrubbed of the password, ≤ 500 characters
    # The Message-ID sent, angle brackets kept. None for failed sends and for sends made before
    # phase 9 (added to existing databases by init_db).
    message_id: str | None = None
    # Phase 10: "initial" (a first message) or "follow_up"; follow-ups link the sent message
    # they follow up.
    kind: str = Field(default="initial")
    parent_id: int | None = Field(default=None, foreign_key="outreach_message.id")


class ContactEmail(SQLModel, table=True):
    """A public contact address found on a lead's website (phase 7). Replaced on each audit."""

    __tablename__ = "contact_email"
    __table_args__ = (UniqueConstraint("company_id", "address"),)

    id: int | None = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="company.id", index=True)
    audit_id: int = Field(foreign_key="audit.id")
    address: str  # normalised: lowercase, no mailto query, <= 254 characters
    method: str  # mailto | text
    source_url: str  # the page it was found on
    rank: int = 0  # 0 = best for this lead
    found_at: datetime = Field(default_factory=utcnow)


class Suppression(SQLModel, table=True):
    """An address or domain that must never be emailed (phase 8). Added and deleted by the user."""

    __tablename__ = "suppression"

    id: int | None = Field(default=None, primary_key=True)
    value: str = Field(unique=True, index=True)  # normalised address or bare domain, lowercase
    kind: str  # address | domain
    reason: str  # opt_out | bounce | manual
    note: str | None = None  # <= 500 characters, trimmed; empty -> None
    company_id: int | None = Field(default=None, foreign_key="company.id")  # lead it came from
    added_at: datetime = Field(default_factory=utcnow)


class InboxMessage(SQLModel, table=True):
    """One examined mailbox message, matched or not (phase 9). Never updated after insert.

    Unmatched rows keep only `key`, `run_id` and `examined_at` (minimal personal data).
    """

    __tablename__ = "inbox_message"

    id: int | None = Field(default=None, primary_key=True)
    # The Message-ID header, or "sha256:<hex>" of From, Date and Subject joined by NUL (R6).
    key: str = Field(unique=True, index=True)
    run_id: int = Field(foreign_key="run.id")
    examined_at: datetime = Field(default_factory=utcnow)
    # The matched lead; None = unmatched.
    company_id: int | None = Field(default=None, foreign_key="company.id", index=True)
    outreach_message_id: int | None = Field(default=None, foreign_key="outreach_message.id")
    kind: str | None = None  # bounce | soft_bounce | opt_out | auto_reply | reply; None = unmatched
    sender: str | None = None  # lowercase address from From
    subject: str | None = None  # <= 200 characters
    received_at: datetime | None = None  # from Date (UTC); examined_at when missing or invalid
    excerpt: str | None = None  # own text, whitespace collapsed, <= 500 characters
    status_code: str | None = None  # DSN status such as 5.1.1, bounces only
    suppressed: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    # Addresses this message would have suppressed that were already on the list.
    already_suppressed: int = 0
