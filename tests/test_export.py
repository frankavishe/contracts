import csv

import pytest
from sqlmodel import Session, select

from friction.models import Company, Run, Signal
from friction.scoring.export import COLUMNS, run_export, safe_cell

from .test_scoring import seed


def read(path):
    raw = path.read_bytes()
    with path.open(newline="", encoding="utf-8-sig") as fh:
        return raw, list(csv.reader(fh))


def test_safe_cell():
    assert safe_cell("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert safe_cell("+255 712 000 000") == "'+255 712 000 000"
    assert safe_cell("-1") == "'-1" and safe_cell("@x") == "'@x"
    assert safe_cell("Clinic") == "Clinic"
    assert safe_cell(None) == "" and safe_cell(4.5) == 4.5


def test_export_rows_in_rank_order_with_columns(engine, tmp_path):
    seed(engine, "Low", [("no_whatsapp", 5)])
    seed(engine, "High", [("slow_mobile", 8), ("no_whatsapp", 5)])
    seed(engine, "Clean")
    out = tmp_path / "out" / "leads.csv"
    run = run_export(engine, out)

    raw, rows = read(out)
    assert raw.startswith(b"\xef\xbb\xbf")
    assert rows[0] == COLUMNS
    body = [dict(zip(COLUMNS, r)) for r in rows[1:]]
    assert [(r["rank"], r["name"], r["score"]) for r in body] == [("1", "High", "13"),
                                                                ("2", "Low", "5")]
    assert body[0]["codes"] == "slow_mobile; no_whatsapp"
    assert body[0]["problems"] == "slow mobile load; no WhatsApp contact"
    assert body[0]["draft"].startswith("Hello High team,")
    assert "WhatsApp" in body[0]["draft"]
    assert (run.stage, run.status, run.found, run.skipped, run.query) == \
        ("export", "success", 2, 0, str(out))


def test_limit_and_min_score(engine, tmp_path):
    seed(engine, "A", [("no_website", 9)])
    seed(engine, "B", [("no_whatsapp", 5)])
    seed(engine, "C", [("no_https_redirect", 4)])
    run = run_export(engine, tmp_path / "a.csv", limit=1)
    assert [r[2] for r in read(tmp_path / "a.csv")[1][1:]] == ["A"]
    assert run.skipped == 2
    run_export(engine, tmp_path / "b.csv", min_score=5)
    assert [r[2] for r in read(tmp_path / "b.csv")[1][1:]] == ["A", "B"]


def test_awkward_text_round_trips_and_formulas_are_guarded(engine, tmp_path):
    cid = seed(engine, "X", [("no_website", 9)])
    with Session(engine) as s:
        c = s.get(Company, cid)
        c.name = 'Kliniki ya "Afya", Mwanza – Ñandú'
        c.address = "Plot 5,\nKisutu"
        c.phone = "+255 712 000 000"
        c.category = "=cmd|' /C calc'!A0"
        s.add(c)
        s.commit()
    run_export(engine, tmp_path / "x.csv")
    row = dict(zip(COLUMNS, read(tmp_path / "x.csv")[1][1]))
    assert row["name"] == 'Kliniki ya "Afya", Mwanza – Ñandú'
    assert row["address"] == "Plot 5,\nKisutu"
    assert row["phone"] == "'+255 712 000 000"
    assert row["category"].startswith("'=")
    assert row["draft"].count("\n") > 3


def test_empty_export_writes_header_and_overwrites(engine, tmp_path):
    out = tmp_path / "leads.csv"
    out.write_text("old content\n")
    seed(engine, "Clean")
    run = run_export(engine, out)
    assert read(out)[1] == [COLUMNS]
    assert run.found == 0


def test_export_rescores_first(engine, tmp_path):
    cid = seed(engine, "A", [("no_whatsapp", 5), ("slow_mobile", 7)])
    run_export(engine, tmp_path / "1.csv")
    with Session(engine) as s:
        s.delete(s.exec(select(Signal).where(Signal.code == "slow_mobile")).one())
        s.commit()
    run_export(engine, tmp_path / "2.csv")  # no manual `score` in between
    assert read(tmp_path / "2.csv")[1][1][10] == "5"
    with Session(engine) as s:
        for x in s.exec(select(Signal).where(Signal.company_id == cid)).all():
            s.delete(x)
        s.commit()
    run_export(engine, tmp_path / "3.csv")
    assert read(tmp_path / "3.csv")[1] == [COLUMNS]
    with Session(engine) as s:
        stages = [(r.stage, r.status) for r in s.exec(select(Run).order_by(Run.id)).all()]
    assert stages == [("score", "success"), ("export", "success")] * 3


def test_unwritable_path_fails_the_run(engine, tmp_path):
    seed(engine, "A", [("no_website", 9)])
    target = tmp_path / "dir.csv"
    target.mkdir()  # a directory cannot be opened as a file
    with pytest.raises(OSError):
        run_export(engine, target)
    with Session(engine) as s:
        run = s.exec(select(Run).where(Run.stage == "export")).one()
    assert run.status == "failed" and run.error


# --- phase 5: review status, note, edited drafts --------------------------------------------------

def test_export_uses_reviews_and_leaves_out_rejected(engine, tmp_path):
    from friction.review.service import save_draft, set_review

    a = seed(engine, "A", [("no_website", 9)])
    b = seed(engine, "B", [("slow_mobile", 7)])
    c = seed(engine, "C", [("no_whatsapp", 5)])
    seed(engine, "D", [("no_https_redirect", 4)])
    with Session(engine) as s:
        set_review(s, a, "rejected", "chain, not a fit")
        set_review(s, b, "to_contact", "call, Monday")
        save_draft(s, b, "Hi B,\nmy own words")
        save_draft(s, c, "")  # reset: a review row without an edited draft
    out = tmp_path / "r.csv"
    run = run_export(engine, out, limit=2)
    _, rows = read(out)
    assert rows[0][-2:] == ["status", "note"]
    body = [dict(zip(COLUMNS, r)) for r in rows[1:]]
    assert [(r["rank"], r["name"]) for r in body] == [("1", "B"), ("2", "C")]
    assert (body[0]["draft"], body[0]["status"], body[0]["note"]) == \
        ("Hi B,\nmy own words", "to_contact", "call, Monday")
    assert body[1]["draft"].startswith("Hello C team,")
    assert (body[1]["status"], body[1]["note"]) == ("new", "")
    # D is beyond the limit; the rejected A is neither written nor counted as skipped
    assert (run.found, run.skipped) == (2, 1)
