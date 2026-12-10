import pytest

from friction.dom.detectors import (
    DOM_CODES,
    GENERIC_BOOKING,
    booking_provider,
    detect_dom,
    detect_stack,
    has_whatsapp,
    no_online_booking,
    no_whatsapp,
)
from friction.dom.render import RenderedPage

from .conftest import FIXTURES
from .fakes import FakeRenderer

URL = "https://site.example/"


def page(fixture: str | None = None, *, html: str | None = None, screenshot=True,
         tmp_path=None) -> RenderedPage:
    html = html if html is not None else (FIXTURES / fixture).read_text(encoding="utf-8")
    shot = str(tmp_path / "shot.png") if tmp_path else "shots/1.png"
    rendered = FakeRenderer({URL: html}, screenshot_fails=not screenshot).render(URL, shot)
    return rendered


@pytest.mark.parametrize("fixture, provider", [
    ("dom_booking_calendly.html", "Calendly"),
    ("dom_wix.html", "Fresha"),
    ("dom_whatsapp_widget.html", GENERIC_BOOKING),
    ("dom_booking_form.html", GENERIC_BOOKING),
    ("dom_bare.html", None),
    ("dom_wordpress.html", None),
])
def test_booking_provider(fixture, provider, tmp_path):
    assert booking_provider(page(fixture, tmp_path=tmp_path)) == provider


def test_provider_found_in_script_src_and_frame_urls(tmp_path):
    p = page(html='<script src="https://assets.calendly.com/assets/external/widget.js"></script>',
             tmp_path=tmp_path)
    assert booking_provider(p) == "Calendly"
    framed = RenderedPage(URL, URL, 200, "<p>x</p>",
                          frame_urls=("https://app.setmore.com/clinic",))
    assert booking_provider(framed) == "Setmore"


def test_facebook_link_is_not_a_booking_link(tmp_path):
    p = page(html='<a href="https://facebook.com/clinic">Facebook</a>', tmp_path=tmp_path)
    assert booking_provider(p) is None


@pytest.mark.parametrize("fixture, expected", [
    ("dom_booking_calendly.html", True),
    ("dom_whatsapp_widget.html", True),
    ("dom_booking_form.html", False),  # number printed as plain text only
    ("dom_bare.html", False),
])
def test_has_whatsapp(fixture, expected, tmp_path):
    assert has_whatsapp(page(fixture, tmp_path=tmp_path)) is expected


def test_whatsapp_in_shadow_root_link_counts():
    # links gathered by the renderer from open shadow roots are not in page.html
    p = RenderedPage(URL, URL, 200, "<div id='widget-host'></div>",
                     links=(("https://wa.me/255700000009", ""),))
    assert has_whatsapp(p)


def test_bare_page_yields_both_findings_with_evidence(tmp_path):
    findings = {f.code: f for f in detect_dom(page("dom_bare.html", tmp_path=tmp_path), 42)}
    assert set(findings) == DOM_CODES
    assert findings["no_online_booking"].severity == 6
    assert findings["no_whatsapp"].severity == 5
    for f in findings.values():
        assert f.evidence["url"] == URL
        assert f.evidence["dom_audit_id"] == 42
        assert f.evidence["screenshot"].endswith("shot.png")
        assert f.evidence["checked"]


def test_good_page_yields_nothing(tmp_path):
    assert detect_dom(page("dom_booking_calendly.html", tmp_path=tmp_path), 1) == []


def test_missing_screenshot_is_marked_unavailable(tmp_path):
    p = page("dom_bare.html", screenshot=False, tmp_path=tmp_path)
    assert no_online_booking(p, 1).evidence["screenshot"] == "unavailable"
    assert no_whatsapp(p, 1).evidence["screenshot"] == "unavailable"


@pytest.mark.parametrize("fixture, stack", [
    ("dom_wordpress.html", ["WordPress"]),
    ("dom_wix.html", ["Wix"]),
    ("dom_bare.html", []),
])
def test_detect_stack(fixture, stack, tmp_path):
    assert detect_stack(page(fixture, tmp_path=tmp_path)) == stack
