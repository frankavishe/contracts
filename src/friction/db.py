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


def _add_missing_columns(engine: Engine) -> None:
    """`create_all` never alters existing tables; add the phase 9 column when missing (R1)."""
    with engine.begin() as conn:
        columns = {row[1] for row in conn.execute(text("PRAGMA table_info(outreach_message)"))}
        if "message_id" not in columns:
            conn.execute(text("ALTER TABLE outreach_message ADD COLUMN message_id VARCHAR"))
