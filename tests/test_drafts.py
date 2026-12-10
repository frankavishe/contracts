from friction.models import Company, Signal
from friction.scoring.drafts import (
    SENTENCES,
    label,
    outreach_draft,
    problem_summary,
    sentence,
)

URL = "https://clinic.co.tz/"


def sig(code, severity=5, **ev):
    return Signal(company_id=1, audit_id=1, code=code, severity=severity, evidence=ev)


CASES = [
    (sig("no_website", 9, maps_url="https://maps.google.com/?cid=1"), "https://maps.google.com/?cid=1"),
    (sig("site_unreachable", 8, url=URL, status=503), "HTTP 503"),
    (sig("site_unreachable", 8, url=URL, error="ConnectTimeout"), "ConnectTimeout"),
    (sig("ssl_invalid", 7, url=URL, error="certificate has expired"), "certificate has expired"),
    (sig("slow_mobile", 8, url=URL, score=22, lcp_ms=9400), "9.4 s"),
    (sig("no_online_booking", 6, url=URL, final_url="https://www.clinic.co.tz/"),
     "https://www.clinic.co.tz/"),
    (sig("no_mobile_viewport", 5, url=URL), URL),
    (sig("no_contact_or_booking", 5, url=URL), URL),
    (sig("no_whatsapp", 5, url=URL), URL),
    (sig("no_https_redirect", 4, url="http://clinic.co.tz/"), "http://clinic.co.tz/"),
]


def test_every_known_code_cites_its_evidence():
    assert {s.code for s, _ in CASES} == set(SENTENCES)
    for s, value in CASES:
        assert value in sentence(s), s.code


def test_slow_mobile_mentions_score_too():
    text = sentence(sig("slow_mobile", 8, url=URL, score=22, lcp_ms=9400))
    assert "22/100" in text and "9.4 s" in text
    assert label(sig("slow_mobile", 8, lcp_ms=9400)) == "slow mobile load (9.4 s)"


def test_missing_values_never_print_none():
    for code in SENTENCES:
        text = sentence(sig(code))
        assert "None" not in text and "()" not in text, code
        assert text.endswith("."), code


def test_unknown_code_uses_generic_sentence():
    s = sig("future_code")
    assert sentence(s) == "My audit flagged an issue on your site (future_code)."
    assert label(s) == "future code"


def test_problem_summary_joins_labels():
    assert problem_summary([sig("no_website", 9), sig("site_unreachable", 8, status=500)]) == \
        "no website; site unreachable (HTTP 500)"


def test_draft_has_greeting_one_line_per_signal_and_placeholder():
    company = Company(place_id="p", name="Afya Clinic")
    signals = [sig("slow_mobile", 8, url=URL, lcp_ms=9400), sig("no_whatsapp", 5, url=URL)]
    draft = outreach_draft(company, signals)
    lines = draft.splitlines()
    assert lines[0] == "Hello Afya Clinic team,"
    bullets = [line for line in lines if line.startswith("- ")]
    assert bullets == [f"- {sentence(s)}" for s in signals]
    assert lines[-1] == "[Your name]"
    assert "booking" not in draft.lower().split("i build")[0]  # no claim without a signal


# --- phase 10: follow-up draft ------------------------------------------------------------------

def test_follow_up_draft_cites_date_and_signals():
    from datetime import date

    from friction.scoring.drafts import FOLLOW_UP_OFFER, follow_up_draft

    company = Company(place_id="p", name="Clinic")
    text = follow_up_draft(company, [sig("no_whatsapp"), sig("ssl_invalid", url=URL)],
                           date(2026, 12, 3))
    assert text.startswith("Hello Clinic team,\n\nI wrote to you on 03 December 2026 about a few "
                           "things I noticed on your website (no WhatsApp contact; invalid SSL "
                           "certificate).")
    assert FOLLOW_UP_OFFER in text and text.endswith("Best regards,\n[Your name]")
    bare = follow_up_draft(company, [], date(2026, 12, 3))
    assert "about how customers find and contact you online." in bare
