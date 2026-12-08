"""Suppression list: normalising, matching, storage, recipient choice (spec 008, research R2–R8)."""

import pytest
from sqlmodel import Session, select

from friction.models import Audit, ContactEmail, OutreachMessage, Suppression
from friction.outreach.suppression import (NO_URL, NO_WWW, add_suppression, best_sendable_email,
                                           domain_warning, find_suppression, list_suppressions,
                                           normalize_value, recipient_prefill, remove_by_id,
                                           remove_suppression, suppression_map)

from .test_scoring import seed


@pytest.fixture
def db(engine):
    with Session(engine) as s:
        yield s


def add_found(engine, cid, *addresses):
    with Session(engine) as s:
        audit = s.exec(select(Audit).where(Audit.company_id == cid)).first()
        for rank, address in enumerate(addresses):
            s.add(ContactEmail(company_id=cid, audit_id=audit.id, address=address,
                               method="mailto", source_url="https://x.co.tz/", rank=rank))
        s.commit()


def add_sent(engine, cid, recipient):
    with Session(engine) as s:
        s.add(OutreachMessage(company_id=cid, recipient=recipient, subject="Hi", body="b",
                              status="sent"))
        s.commit()


# --- normalising -------------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    (" Info@Clinic.CO.tz ", ("info@clinic.co.tz", "address")),
    ("mailto:A@X.com?subject=Hi", ("a@x.com", "address")),
    ("Spa.Co.Tz", ("spa.co.tz", "domain")),
    ("mail.spa.co.tz", ("mail.spa.co.tz", "domain")),
])
def test_normalize_valid(raw, expected):
    assert normalize_value(raw) == expected


@pytest.mark.parametrize("raw, message", [
    ("www.spa.co.tz", NO_WWW),
    ("https://spa.co.tz", NO_URL),
    ("spa.co.tz/contact", NO_URL),
    ("spa", "Enter an email address"),
    ("a b.com", "Enter an email address"),
    ("", "Enter an email address"),
    ("a@b@c.com", "Enter an email address"),
    ("a@nodot", "Enter an email address"),
])
def test_normalize_refused(raw, message):
    with pytest.raises(ValueError, match=message.replace(".", r"\.")):
        normalize_value(raw)


# --- matching ----------------------------------------------------------------------------------

def test_address_entry_matches_exactly_in_any_case(db):
    add_suppression(db, "info@clinic.co.tz", "opt_out")
    assert find_suppression(db, "INFO@Clinic.co.tz").value == "info@clinic.co.tz"
    assert find_suppression(db, "other@clinic.co.tz") is None


def test_domain_entry_covers_subdomains_not_lookalikes(db):
    add_suppression(db, "spa.co.tz", "manual")
    assert find_suppression(db, "bookings@spa.co.tz").value == "spa.co.tz"
    assert find_suppression(db, "hello@mail.spa.co.tz").value == "spa.co.tz"
    assert find_suppression(db, "owner@notspa.co.tz") is None
    assert find_suppression(db, "not an address") is None


def test_address_entry_wins_over_domain(db):
    add_suppression(db, "spa.co.tz", "manual")
    add_suppression(db, "a@spa.co.tz", "bounce")
    assert find_suppression(db, "a@spa.co.tz").reason == "bounce"
    assert find_suppression(db, "b@spa.co.tz").reason == "manual"


def test_suppression_map(db):
    add_suppression(db, "spa.co.tz", "manual")
    add_suppression(db, "x@clinic.co.tz", "opt_out")
    found = suppression_map(db, ["a@spa.co.tz", "X@Clinic.co.tz", "y@clinic.co.tz", "bad"])
    assert set(found) == {"a@spa.co.tz", "x@clinic.co.tz"}
    assert suppression_map(db, []) == {}


# --- storage -----------------------------------------------------------------------------------

def test_add_twice_leaves_entry_unchanged(db, engine):
    cid = seed(engine, "Clinic")
    entry, created = add_suppression(db, "Info@Clinic.co.tz", "opt_out", "  asked  ", cid)
    assert created and entry.note == "asked" and entry.company_id == cid
    again, created = add_suppression(db, "info@clinic.co.tz", "bounce", "other")
    assert not created and again.id == entry.id and again.reason == "opt_out"
    assert len(db.exec(select(Suppression)).all()) == 1


def test_blank_note_is_none(db):
    entry, _ = add_suppression(db, "a@b.co.tz", "manual", "   ")
    assert entry.note is None


@pytest.mark.parametrize("kwargs, message", [
    ({"reason": "spam"}, "Unknown reason"),
    ({"reason": "manual", "note": "x" * 501}, "longer than 500"),
    ({"reason": "manual", "company_id": 999}, "Unknown lead"),
])
def test_add_refused_stores_nothing(db, kwargs, message):
    with pytest.raises(ValueError, match=message):
        add_suppression(db, "a@b.co.tz", **kwargs)
    assert db.exec(select(Suppression)).all() == []


def test_remove_and_list(db):
    add_suppression(db, "a@b.co.tz", "manual")
    second, _ = add_suppression(db, "c.co.tz", "manual")
    assert [e.value for e in list_suppressions(db)] == ["c.co.tz", "a@b.co.tz"]
    assert remove_suppression(db, "A@B.co.tz") is True
    assert remove_suppression(db, "a@b.co.tz") is False
    assert remove_suppression(db, "not valid") is False
    assert remove_by_id(db, second.id).value == "c.co.tz"
    assert remove_by_id(db, second.id) is None
    assert list_suppressions(db) == []


def test_domain_warning(db):
    address, _ = add_suppression(db, "a@b.co.tz", "manual")
    domain, _ = add_suppression(db, "spa.co.tz", "manual")
    shared, _ = add_suppression(db, "gmail.com", "manual")
    assert domain_warning(address) is None
    assert "Every address at spa.co.tz" in domain_warning(domain)
    assert "shared mail service" not in domain_warning(domain)
    assert "shared mail service" in domain_warning(shared)


# --- recipient choice --------------------------------------------------------------------------

def test_best_sendable_email_skips_suppressed(db, engine):
    cid = seed(engine, "Clinic")
    add_found(engine, cid, "info@clinic.co.tz", "owner@gmail.com")
    assert best_sendable_email(db, cid).address == "info@clinic.co.tz"
    add_suppression(db, "info@clinic.co.tz", "opt_out")
    assert best_sendable_email(db, cid).address == "owner@gmail.com"
    add_suppression(db, "gmail.com", "manual")
    assert best_sendable_email(db, cid) is None


def test_recipient_prefill_order(db, engine):
    cid = seed(engine, "Clinic")
    assert recipient_prefill(db, cid) == ""
    add_found(engine, cid, "info@clinic.co.tz", "hello@clinic.co.tz")
    assert recipient_prefill(db, cid) == "info@clinic.co.tz"
    add_sent(engine, cid, "Boss@Clinic.co.tz")
    assert recipient_prefill(db, cid) == "Boss@Clinic.co.tz"
    add_suppression(db, "boss@clinic.co.tz", "opt_out")
    assert recipient_prefill(db, cid) == "info@clinic.co.tz"
    add_suppression(db, "info@clinic.co.tz", "opt_out")
    assert recipient_prefill(db, cid) == "hello@clinic.co.tz"
    add_suppression(db, "clinic.co.tz", "manual")
    assert recipient_prefill(db, cid) == ""
