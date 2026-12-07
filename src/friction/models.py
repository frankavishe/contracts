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
