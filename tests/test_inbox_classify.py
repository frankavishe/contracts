"""Classification and own-text extraction over .eml fixtures (research R3–R6). No DB."""

from datetime import timedelta
from email import message_from_bytes, policy

from friction.inbox.classify import DELIVERY_NOTICE, own_text, parse

from .fakes import load_eml


def kind(name):
    return parse(load_eml(name)).kind


# --- US1: bounces ------------------------------------------------------------------------------

def test_dsn_hard_bounce():
    p = parse(load_eml("dsn_hard.eml"))
    assert p.kind == "bounce"
    assert p.failed == (("info@clinic.co.tz", "5.1.1"),)
    assert "<sent-1@example.com>" in p.references
    assert "5.1.1" in p.excerpt and "info@clinic.co.tz" in p.excerpt
    assert p.key == "<dsn-hard-1@mx.clinic.co.tz>"


def test_dsn_soft_bounce():
    p = parse(load_eml("dsn_soft.eml"))
    assert p.kind == "soft_bounce" and p.failed == (("info@clinic.co.tz", "4.2.2"),)


def test_text_bounce():
    p = parse(load_eml("bounce_text.eml"))
    assert p.kind == "bounce" and p.failed == (("info@clinic.co.tz", "5.0.0"),)
    assert "User unknown" in p.excerpt


def test_text_bounce_without_permanent_phrase_is_only_a_notice():
    raw = (b"From: MAILER-DAEMON@mx.clinic.co.tz\r\nSubject: Delivery delayed\r\n"
           b"Message-ID: <n-1@mx>\r\n\r\nStill trying to deliver to info@clinic.co.tz.\r\n")
    assert parse(raw).kind == DELIVERY_NOTICE


def test_newsletter_is_not_a_bounce():
    p = parse(load_eml("newsletter.eml"))
    assert p.kind == "reply" and p.failed == () and p.references == ()


# --- US2: opt-outs -----------------------------------------------------------------------------

def test_opt_out_in_own_text():
    p = parse(load_eml("optout_reply.eml"))
    assert p.kind == "opt_out" and p.sender == "owner@spa.co.tz"
    assert p.excerpt == "No thanks, please remove me from your list."


def test_quoted_no_thanks_is_a_reply():
    assert kind("quoted_only_no_thanks.eml") == "reply"


def test_bare_stop_line_is_opt_out():
    assert kind("colleague_optout.eml") == "opt_out"


def plain(body: str, subject="Re: hello", extra="") -> bytes:
    return (f"From: owner@spa.co.tz\r\nSubject: {subject}\r\nMessage-ID: <x@spa>\r\n{extra}"
            f"Content-Type: text/plain; charset=utf-8\r\n\r\n{body}").encode()


def test_stop_inside_a_sentence_is_a_reply():
    assert parse(plain("Thanks. Please stop by our office on Monday.")).kind == "reply"
    assert parse(plain("Stop\r\n")).kind == "opt_out"
    assert parse(plain("Don\u2019t contact us again.")).kind == "opt_out"
    assert parse(plain("We are not interested.")).kind == "opt_out"
    assert parse(plain("Nothanks")).kind == "reply"


def test_html_only_unsubscribe_reply():
    raw = (b"From: owner@spa.co.tz\r\nSubject: Re: hi\r\nMessage-ID: <h@spa>\r\n"
           b"Content-Type: text/html; charset=utf-8\r\n\r\n"
           b"<html><body><p>Unsubscribe</p><blockquote>reply \"no thanks\"</blockquote>"
           b"</body></html>")
    p = parse(raw)
    assert p.kind == "opt_out" and p.excerpt == "Unsubscribe"


def test_html_quote_alone_is_not_opt_out():
    raw = (b"From: owner@spa.co.tz\r\nSubject: Re: hi\r\nMessage-ID: <h2@spa>\r\n"
           b"Content-Type: text/html; charset=utf-8\r\n\r\n"
           b"<div>Sounds good</div><blockquote>reply \"no thanks\"</blockquote>")
    assert parse(raw).kind == "reply"


def test_wrote_line_split_over_two_lines_is_cut():
    msg = message_from_bytes(load_eml("quoted_only_no_thanks.eml"), policy=policy.default)
    assert own_text(msg) == "Sounds interesting, what would it cost?"


def test_original_message_and_from_sent_blocks_are_cut():
    assert parse(plain("Ok\r\n-----Original Message-----\r\nno thanks")).excerpt == "Ok"
    body = "Fine\r\nFrom: Me <me@example.com>\r\nSent: Monday\r\nremove me"
    assert parse(plain(body)).kind == "reply"


def test_signature_is_cut():
    p = parse(load_eml("reply_ordinary.eml"))
    assert p.kind == "reply" and p.excerpt == "Call me Tuesday."


# --- US3: auto-replies -------------------------------------------------------------------------

def test_auto_reply_wins_over_stop_by():
    assert kind("auto_reply.eml") == "auto_reply"


def test_auto_reply_headers_and_subjects():
    assert parse(plain("Away", extra="X-Autoreply: yes\r\n")).kind == "auto_reply"
    assert parse(plain("Away", extra="Precedence: auto_reply\r\n")).kind == "auto_reply"
    assert parse(plain("Away", extra="Auto-Submitted: no\r\n")).kind == "reply"
    assert parse(plain("unsubscribe", subject="Automatic reply: hi")).kind == "auto_reply"


# --- keys and fields (R6) ------------------------------------------------------------------------

def test_missing_message_id_gets_stable_fingerprint():
    a = parse(load_eml("no_message_id.eml"))
    b = parse(load_eml("no_message_id.eml"))
    assert a.key.startswith("sha256:") and a.key == b.key and len(a.key) == 7 + 64


def test_received_at_is_utc_and_bad_date_is_none():
    p = parse(load_eml("optout_reply.eml"))  # +0300
    assert p.received_at.utcoffset() == timedelta(0) and p.received_at.hour == 5
    assert parse(plain("hi", extra="Date: not a date\r\n")).received_at is None


def test_subject_and_excerpt_are_capped():
    p = parse(plain("word " * 300, subject="S" * 300))
    assert len(p.subject) == 200 and len(p.excerpt) == 500
