from pathlib import Path

import pytest

from friction.audit import detectors as d
from friction.audit.fetch import SiteSnapshot
from friction.audit.pagespeed import PageSpeedResult
from friction.models import Company

FIXTURES = Path(__file__).parent / "fixtures"
URL = "https://clinic.co.tz/"


def html(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def company(website=URL):
    return Company(place_id="P1", name="Clinic", website=website,
                   maps_url="https://maps.google.com/?cid=1")


def snap(**kw):
    base = {"requested_url": URL, "final_url": URL, "status": 200,
            "html": html("site_good.html"), "http_probe_url": "http://clinic.co.tz/",
            "http_final_url": URL, "http_redirects_to_https": True}
    base.update(kw)
    return SiteSnapshot(**base)


def psi(score, lcp):
    return PageSpeedResult(url=URL, score=score, lcp_ms=lcp, fcp_ms=1000.0,
                           report_url="https://pagespeed.web.dev/analysis?url=x")


def codes(findings):
    return sorted(f.code for f in findings)


def test_finding_requires_evidence_and_valid_severity():
    with pytest.raises(ValueError):
        d.Finding("x", 5, {})
    with pytest.raises(ValueError):
        d.Finding("x", 11, {"url": URL})


def test_healthy_site_has_no_signals():
    assert d.detect(company(), snap(), psi(92, 1850)) == []


def test_no_website():
    f = d.no_website(company(website=None), None, None)
    assert f.code == "no_website" and f.severity == 9
    assert f.evidence["maps_url"] == "https://maps.google.com/?cid=1"
    assert d.no_website(company(), None, None) is None
    assert codes(d.detect(company(website=None), None, None)) == ["no_website"]


def test_site_unreachable_by_status_and_error():
    f = d.site_unreachable(company(), snap(status=503, html=None), None)
    assert f.severity == 8 and f.evidence["status"] == 503
    down = snap(status=None, final_url=None, html=None, error="getaddrinfo failed",
                http_final_url=None, http_redirects_to_https=None)
    assert d.site_unreachable(company(), down, None).evidence["error"] == "getaddrinfo failed"
    assert codes(d.detect(company(), down, None)) == ["site_unreachable"]
    assert d.site_unreachable(company(), snap(), None) is None


def test_blocked_site_has_no_site_signals():
    blocked = SiteSnapshot(requested_url=URL, blocked_by_robots=True)
    assert d.detect(company(), blocked, None) == []


def test_ssl_invalid():
    bad = snap(ssl_error="CERTIFICATE_VERIFY_FAILED", final_url="http://clinic.co.tz/")
    f = d.ssl_invalid(company(), bad, None)
    assert f.severity == 7 and "CERTIFICATE" in f.evidence["error"]
    assert d.ssl_invalid(company(), snap(), None) is None
    # SSL failure with no http fallback: ssl_invalid only, not unreachable
    only_ssl = snap(ssl_error="SSL", status=None, html=None, final_url=None,
                    http_redirects_to_https=True)
    assert codes(d.detect(company(), only_ssl, None)) == ["ssl_invalid"]


def test_no_https_redirect():
    plain = snap(http_final_url="http://clinic.co.tz/", http_redirects_to_https=False)
    f = d.no_https_redirect(company(), plain, None)
    assert f.severity == 4 and f.evidence["final_url"] == "http://clinic.co.tz/"
    assert d.no_https_redirect(company(), snap(), None) is None
    assert d.no_https_redirect(company(), snap(http_redirects_to_https=None), None) is None


@pytest.mark.parametrize("score,lcp,severity", [
    (45, 3000, 6), (35, 3000, 7), (20, 3000, 8), (80, 4500, 6), (80, 6500, 7), (80, 9000, 8),
])
def test_slow_mobile_severity(score, lcp, severity):
    f = d.slow_mobile(company(), snap(), psi(score, lcp))
    assert f.code == "slow_mobile" and f.severity == severity
    assert f.evidence["score"] == score and f.evidence["report_url"]


def test_slow_mobile_negative():
    assert d.slow_mobile(company(), snap(), psi(50, 4000)) is None
    assert d.slow_mobile(company(), snap(), None) is None


def test_no_mobile_viewport():
    f = d.no_mobile_viewport(company(), snap(html=html("site_no_viewport.html")), None)
    assert f.severity == 5 and f.evidence["url"] == URL
    assert d.no_mobile_viewport(company(), snap(html=html("site_no_contact.html")), None) is None
    assert d.no_mobile_viewport(company(), snap(html=None), None) is None


def test_no_contact_or_booking():
    f = d.no_contact_or_booking(company(), snap(html=html("site_no_contact.html")), None)
    assert f.severity == 5 and "<form>" in f.evidence["checked"]
    assert d.no_contact_or_booking(company(), snap(), None) is None
    assert d.no_contact_or_booking(company(), snap(html=html("site_no_viewport.html")),
                                   None) is None  # mailto link


@pytest.mark.parametrize("fragment", [
    '<a href="https://wa.me/255700000000">Chat</a>',
    '<form action="/contact"></form>',
    '<a href="/huduma">Weka miadi</a>',
    '<a href="/reservations">Visit</a>',
])
def test_contact_variants(fragment):
    assert d.has_contact_or_booking(d.parse_page(f"<html><body>{fragment}</body></html>"))
