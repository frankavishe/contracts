"""Outreach drafts from stored signals (research R3). Pure; every sentence cites one signal.

Templates never invent a value: when the evidence lacks one, a shorter sentence is used.
"""

from collections.abc import Callable, Iterable
from datetime import date

from friction.models import Company, Signal

Template = Callable[[dict], str]


def _url(ev: dict) -> str | None:
    return ev.get("final_url") or ev.get("url")


def _on(ev: dict) -> str:
    url = _url(ev)
    return f" on {url}" if url else ""


def _seconds(ev: dict) -> str | None:
    ms = ev.get("lcp_ms")
    return f"{ms / 1000:.1f} s" if isinstance(ms, int | float) else None


def _no_website(ev: dict) -> str:
    maps = ev.get("maps_url")
    where = f" ({maps})" if maps else ""
    return (f"Your Google listing{where} has no website, so customers who search for you "
            "online have nowhere to go.")


def _site_unreachable(ev: dict) -> str:
    url = ev.get("url")
    if ev.get("status") is not None:
        why = f"it returned HTTP {ev['status']}"
    elif ev.get("error"):
        why = f"it failed with: {ev['error']}"
    else:
        why = "it did not respond"
    return f"When I tried to open your website{f' ({url})' if url else ''}, {why}."


def _ssl_invalid(ev: dict) -> str:
    url = ev.get("url")
    err = f" ({ev['error']})" if ev.get("error") else ""
    return (f"Browsers warn visitors that your website{f' ({url})' if url else ''} is not "
            f"secure because its SSL certificate is invalid{err}.")


def _slow_mobile(ev: dict) -> str:
    secs, score = _seconds(ev), ev.get("score")
    facts = []
    if secs:
        facts.append(f"took {secs} to show its main content on mobile")
    if score is not None:
        facts.append(f"scored {score}/100 in Google's mobile speed test")
    what = " and ".join(facts) if facts else "loads slowly on mobile"
    url = _url(ev)
    return f"Your home page{f' ({url})' if url else ''} {what}."


def _no_online_booking(ev: dict) -> str:
    return f"I could not find a way to book an appointment online{_on(ev)}."


def _no_mobile_viewport(ev: dict) -> str:
    url = _url(ev)
    return (f"Your website{f' ({url})' if url else ''} is not set up for phones, so visitors "
            "have to zoom and scroll sideways.")


def _no_contact_or_booking(ev: dict) -> str:
    return f"I could not find a clickable phone number, contact form or booking link{_on(ev)}."


def _no_whatsapp(ev: dict) -> str:
    return f"There is no WhatsApp button{_on(ev)}, which is how many customers prefer to reach you."


def _no_https_redirect(ev: dict) -> str:
    url = ev.get("url")
    return (f"The insecure address{f' {url}' if url else ''} does not redirect to the secure "
            "https version of your site.")


SENTENCES: dict[str, Template] = {
    "no_website": _no_website,
    "site_unreachable": _site_unreachable,
    "ssl_invalid": _ssl_invalid,
    "slow_mobile": _slow_mobile,
    "no_online_booking": _no_online_booking,
    "no_mobile_viewport": _no_mobile_viewport,
    "no_contact_or_booking": _no_contact_or_booking,
    "no_whatsapp": _no_whatsapp,
    "no_https_redirect": _no_https_redirect,
}


def _slow_label(ev: dict) -> str:
    secs = _seconds(ev)
    if secs:
        return f"slow mobile load ({secs})"
    if ev.get("score") is not None:
        return f"slow mobile load (score {ev['score']}/100)"
    return "slow mobile load"


def _unreachable_label(ev: dict) -> str:
    if ev.get("status") is not None:
        return f"site unreachable (HTTP {ev['status']})"
    return "site unreachable"


LABELS: dict[str, Template] = {
    "no_website": lambda ev: "no website",
    "site_unreachable": _unreachable_label,
    "ssl_invalid": lambda ev: "invalid SSL certificate",
    "slow_mobile": _slow_label,
    "no_online_booking": lambda ev: "no online booking",
    "no_mobile_viewport": lambda ev: "not mobile-friendly",
    "no_contact_or_booking": lambda ev: "no contact or booking path",
    "no_whatsapp": lambda ev: "no WhatsApp contact",
    "no_https_redirect": lambda ev: "no HTTPS redirect",
}

OFFER = ("I build fast, mobile-friendly websites with online booking for businesses like yours, "
         "and could fix this within a week. Would a short call this week suit you?")


def sentence(signal: Signal) -> str:
    template = SENTENCES.get(signal.code)
    if template is None:
        return f"My audit flagged an issue on your site ({signal.code})."
    return template(signal.evidence or {})


def label(signal: Signal) -> str:
    template = LABELS.get(signal.code)
    return template(signal.evidence or {}) if template else signal.code.replace("_", " ")


def problem_summary(signals: Iterable[Signal]) -> str:
    return "; ".join(label(s) for s in signals)


def outreach_draft(company: Company, signals: Iterable[Signal]) -> str:
    lines = [f"Hello {company.name} team,", "",
             "I looked at how customers find and contact you online and noticed:"]
    lines += [f"- {sentence(s)}" for s in signals]
    lines += ["", OFFER, "", "Best regards,", "[Your name]"]
    return "\n".join(lines)


FOLLOW_UP_OFFER = ("If it would help, I am happy to send a short plan or have a quick call. If "
                   "now is not a good time, just let me know and I will not follow up again.")


def follow_up_draft(company: Company, signals: Iterable[Signal], sent_on: date) -> str:
    """A short follow-up to the earlier message (phase 10). Only stored facts are used."""
    summary = problem_summary(signals)
    about = (f"about a few things I noticed on your website ({summary})" if summary
             else "about how customers find and contact you online")
    lines = [f"Hello {company.name} team,", "",
             (f"I wrote to you on {sent_on:%d %B %Y} {about}. I wanted to check whether my "
              "note reached you."), "", FOLLOW_UP_OFFER, "", "Best regards,", "[Your name]"]
    return "\n".join(lines)
