from sqlalchemy.engine import Engine
from sqlmodel import SQLModel, create_engine

from friction import models  # noqa: F401  (register tables)


def make_engine(db_path: str) -> Engine:
    url = "sqlite://" if db_path == ":memory:" else f"sqlite:///{db_path}"
    return create_engine(url)


def init_db(engine: Engine) -> None:
    SQLModel.metadata.create_all(engine)
