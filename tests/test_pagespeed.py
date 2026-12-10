import httpx
import pytest

from friction.audit.pagespeed import PageSpeedClient, PageSpeedError

from .conftest import load_fixture


def _client(handler):
    return PageSpeedClient(httpx.Client(transport=httpx.MockTransport(handler)), "SECRET",
                           sleep=lambda s: None)


def test_parses_slow_result_and_sends_params():
    seen = {}

    def handler(request):
        seen.update(dict(request.url.params))
        return httpx.Response(200, json=load_fixture("psi_mobile_slow.json"))

    result = _client(handler).run("https://clinic.co.tz/")
    assert seen["key"] == "SECRET"
    assert seen["strategy"] == "mobile"
    assert seen["url"] == "https://clinic.co.tz/"
    assert result.score == 27
    assert result.lcp_ms == pytest.approx(9120.5)
    assert result.fcp_ms == pytest.approx(3400.2)
    assert "SECRET" not in result.report_url
    assert result.report_url.startswith("https://pagespeed.web.dev/analysis?url=https%3A")


def test_error_status_raises():
    def handler(request):
        return httpx.Response(400, json={"error": {"message": "Lighthouse returned error"}})

    with pytest.raises(PageSpeedError, match="400"):
        _client(handler).run("https://clinic.co.tz/")


def test_transport_error_raises_without_key():
    def handler(request):
        raise httpx.ReadTimeout("timed out")

    with pytest.raises(PageSpeedError) as info:
        _client(handler).run("https://clinic.co.tz/")
    assert "SECRET" not in str(info.value)
