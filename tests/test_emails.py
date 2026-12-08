from pathlib import Path

import pytest

from friction.audit.emails import (
    EmailHit,
    extract_emails,
    find_contact_link,
    normalize_email,
    rank_emails,
)

FIXTURES = Path(__file__).parent / "fixtures"
HOME = "https://www.clinic.co.tz/"
CONTACT = "https://www.clinic.co.tz/contact-us"


def page(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def addresses(hits):
    return [(h.address, h.method) for h in hits]


def test_extract_from_home_page_fixture():
    hits = extract_emails(page("site_emails.html"), HOME)
    assert addresses(hits) == [
        ("info@clinic.co.tz", "mailto"),
        ("a@clinic.co.tz", "mailto"),
        ("b@gmail.com", "mailto"),
        ("bookings@clinic.co.tz", "text"),
        ("owner@clinic.co.tz", "text"),
    ]
    assert all(h.source_url == HOME for h in hits)


@pytest.mark.parametrize("raw", [
    "logo@2x.png", "user@example.com", "x@sub.example.org", "abc@sentry.wixpress.com",
    "abc@o123.ingest.sentry.io", "noreply@clinic.co.tz", "No-Reply@clinic.co.tz",
    "donotreply@clinic.co.tz", "do-not-reply@clinic.co.tz", "font@1x.woff2", "no-at-sign",
    "a@b", "two@@x.com", "x" * 250 + "@clinic.co.tz", "info@old-clinic.example",
    "me@site.test", "me@host.invalid", "me@box.localhost",
])
def test_normalize_rejects(raw):
    assert normalize_email(raw) is None


@pytest.mark.parametrize("raw,expected", [
    ("Info@Clinic.CO.TZ", "info@clinic.co.tz"),
    ("  <hello@clinic.co.tz>. ", "hello@clinic.co.tz"),
    ("first.last+tag@mail.clinic.co.tz", "first.last+tag@mail.clinic.co.tz"),
])
def test_normalize_accepts(raw, expected):
    assert normalize_email(raw) == expected


def test_hidden_content_and_comments_ignored():
    html = ("<script>x='s@clinic.co.tz'</script><style>/* c@clinic.co.tz */</style>"
            "<!-- h@clinic.co.tz --><svg><text>v@clinic.co.tz</text></svg><p>ok@clinic.co.tz</p>")
    assert addresses(extract_emails(html, HOME)) == [("ok@clinic.co.tz", "text")]


def test_mailto_percent_encoding_and_separators():
    html = '<a href="MAILTO:info%40clinic.co.tz;sales@clinic.co.tz?cc=x@clinic.co.tz">x</a>'
    assert addresses(extract_emails(html, HOME)) == [("info@clinic.co.tz", "mailto"),
                                                     ("sales@clinic.co.tz", "mailto")]


def test_obfuscated_addresses_not_decoded():
    assert extract_emails("<p>info [at] clinic [dot] co.tz</p>", HOME) == []


def test_find_contact_link_in_fixture():
    assert find_contact_link(page("site_emails.html"), HOME) == CONTACT


@pytest.mark.parametrize("html,expected", [
    ('<a href="https://clinic.co.tz/kontakt">K</a>', "https://clinic.co.tz/kontakt"),
    ('<a href="/about">Wasiliana nasi</a>', "https://www.clinic.co.tz/about"),
    ('<a href="mailto:contact@clinic.co.tz">contact</a>', None),
    ('<a href="tel:123">contact</a>', None),
    ('<a href="https://other.com/contact">contact</a>', None),
    ('<a href="/#contact">Contact</a>', None),  # the home page itself
    ('<a href="/about">About</a>', None),
    ('<a href="/contact#form">Contact</a>', "https://www.clinic.co.tz/contact"),
])
def test_find_contact_link_cases(html, expected):
    assert find_contact_link(html, HOME) == expected


def test_rank_own_domain_then_mailto_then_home():
    hits = [
        EmailHit("owner@gmail.com", "mailto", HOME),
        EmailHit("hello@clinic.co.tz", "text", CONTACT),
        EmailHit("desk@clinic.co.tz", "text", HOME),
        EmailHit("info@mail.clinic.co.tz", "mailto", CONTACT),
        EmailHit("sales@clinic.co.tz", "mailto", HOME),
    ]
    ranked = [h.address for h in rank_emails(hits, HOME)]
    assert ranked == ["sales@clinic.co.tz", "info@mail.clinic.co.tz", "desk@clinic.co.tz",
                      "hello@clinic.co.tz", "owner@gmail.com"]


def test_rank_dedupes_keeping_best_evidence():
    hits = [EmailHit("info@clinic.co.tz", "text", CONTACT),
            EmailHit("info@clinic.co.tz", "mailto", CONTACT),
            EmailHit("info@clinic.co.tz", "text", HOME)]
    assert rank_emails(hits, HOME) == [EmailHit("info@clinic.co.tz", "mailto", CONTACT)]


def test_rank_caps_at_20():
    hits = [EmailHit(f"u{i}@clinic.co.tz", "text", HOME) for i in range(25)]
    ranked = rank_emails(hits, HOME)
    assert len(ranked) == 20
    assert ranked[0].address == "u0@clinic.co.tz"
