from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlmodel import SQLModel, create_engine

from friction import models  # noqa: F401  (register tables)


def make_engine(db_path: str) -> Engine:
    url = "sqlite://" if db_path == ":memory:" else f"sqlite:///{db_path}"
    return create_engine(url)


def init_db(engine: Engine) -> None:
    SQLModel.metadata.create_all(engine)
    _add_missing_columns(engine)


# (table, column, DDL) added after their table first shipped; `create_all` never alters tables.
_LATE_COLUMNS = (
    ("outreach_message", "message_id", "VARCHAR"),  # phase 9, research R1
    ("inbox_message", "already_suppressed", "INTEGER NOT NULL DEFAULT 0"),  # phase 9, T029
    ("outreach_message", "kind", "VARCHAR NOT NULL DEFAULT 'initial'"),  # phase 10
    ("outreach_message", "parent_id", "INTEGER REFERENCES outreach_message(id)"),  # phase 10
    ("lead_review", "follow_up_draft", "VARCHAR"),  # phase 10
)


def _add_missing_columns(engine: Engine) -> None:
    """Add each late column to an existing table when it is missing. Safe to call twice."""
    with engine.begin() as conn:
        for table, column, ddl in _LATE_COLUMNS:
            columns = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}
            if column not in columns:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
