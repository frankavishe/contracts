from datetime import UTC, datetime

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
