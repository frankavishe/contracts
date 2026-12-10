"""init_db adds outreach_message.message_id to databases made before phase 9 (research R1)."""

from sqlalchemy import text

from friction.db import init_db, make_engine

OLD_TABLE = """CREATE TABLE outreach_message (
    id INTEGER PRIMARY KEY, company_id INTEGER NOT NULL, run_id INTEGER,
    recipient VARCHAR NOT NULL, subject VARCHAR NOT NULL, body VARCHAR NOT NULL,
    sent_at DATETIME NOT NULL, status VARCHAR NOT NULL, error VARCHAR)"""


def columns(engine):
    with engine.connect() as conn:
        return [r[1] for r in conn.execute(text("PRAGMA table_info(outreach_message)"))]


def test_adds_missing_column_keeps_rows_and_is_repeatable(tmp_path):
    engine = make_engine(str(tmp_path / "old.db"))
    with engine.begin() as conn:
        conn.execute(text(OLD_TABLE))
        conn.execute(text("INSERT INTO outreach_message (company_id, recipient, subject, body, "
                          "sent_at, status) VALUES (1, 'a@b.co.tz', 'Hi', 'Body', "
                          "'2026-12-01 10:00:00', 'sent')"))
    assert "message_id" not in columns(engine)
    init_db(engine)
    assert "message_id" in columns(engine)
    init_db(engine)  # harmless the second time
    assert columns(engine).count("message_id") == 1
    with engine.connect() as conn:
        row = conn.execute(text("SELECT recipient, subject, status, message_id "
                                "FROM outreach_message")).one()
    assert tuple(row) == ("a@b.co.tz", "Hi", "sent", None)


def test_new_database_has_column_and_inbox_table(tmp_path):
    engine = make_engine(str(tmp_path / "new.db"))
    init_db(engine)
    init_db(engine)
    assert "message_id" in columns(engine)
    with engine.connect() as conn:
        tables = {r[0] for r in conn.execute(text("SELECT name FROM sqlite_master"))}
    assert "inbox_message" in tables


def test_adds_already_suppressed_to_old_inbox_table(tmp_path):
    engine = make_engine(str(tmp_path / "inbox.db"))
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE inbox_message (id INTEGER PRIMARY KEY, "
                          "key VARCHAR NOT NULL UNIQUE, run_id INTEGER NOT NULL, "
                          "examined_at DATETIME NOT NULL, suppressed JSON NOT NULL)"))
        conn.execute(text("INSERT INTO inbox_message (key, run_id, examined_at, suppressed) "
                          "VALUES ('<a@b>', 1, '2026-12-08 10:00:00', '[]')"))
    init_db(engine)
    init_db(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT key, already_suppressed FROM inbox_message")).one() \
            == ("<a@b>", 0)


def test_adds_follow_up_columns_to_old_tables(tmp_path):
    engine = make_engine(str(tmp_path / "pre10.db"))
    with engine.begin() as conn:
        conn.execute(text(OLD_TABLE))
        conn.execute(text("INSERT INTO outreach_message (company_id, recipient, subject, body, "
                          "sent_at, status) VALUES (1, 'a@b.co.tz', 'Hi', 'Body', "
                          "'2026-12-01 10:00:00', 'sent')"))
        conn.execute(text("CREATE TABLE lead_review (id INTEGER PRIMARY KEY, "
                          "company_id INTEGER NOT NULL UNIQUE, status VARCHAR NOT NULL, "
                          "note VARCHAR, draft VARCHAR, updated_at DATETIME NOT NULL)"))
        conn.execute(text("INSERT INTO lead_review (company_id, status, updated_at) "
                          "VALUES (1, 'contacted', '2026-12-01 10:00:00')"))
    init_db(engine)
    init_db(engine)
    with engine.connect() as conn:
        assert tuple(conn.execute(text("SELECT kind, parent_id FROM outreach_message")).one()) \
            == ("initial", None)
        assert conn.execute(text("SELECT follow_up_draft FROM lead_review")).one() == (None,)
