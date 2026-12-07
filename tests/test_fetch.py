import httpx

from friction.audit.fetch import fetch_site, normalize_url
from friction.audit.robots import RobotsChecker

HTML = {"content-type": "text/html; charset=utf-8"}


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _fetch(handler, url="https://clinic.co.tz", robots=None):
    return fetch_site(_client(handler), url, robots, sleep=lambda s: None)


def test_normalize_url():
    assert normalize_url(" Clinic.co.tz ") == "https://clinic.co.tz/"
    assert normalize_url("http://clinic.co.tz/home#top") == "http://clinic.co.tz/home"


def test_https_site_with_redirect_from_http():
    def handler(request):
        if request.url.scheme == "http":
            return httpx.Response(301, headers={"location": "https://clinic.co.tz/"})
        return httpx.Response(200, headers=HTML, text="<html>ok</html>")

    snap = _fetch(handler)
    assert snap.reachable and snap.status == 200
    assert snap.html == "<html>ok</html>"
    assert snap.http_redirects_to_https is True
    assert snap.ssl_error is None and snap.error is None


def test_http_not_redirected():
    snap = _fetch(lambda r: httpx.Response(200, headers=HTML, text="hi"))
    assert snap.http_redirects_to_https is False
    assert snap.http_final_url == "http://clinic.co.tz/"


def test_ssl_error_falls_back_to_http_content():
    def handler(request):
        if request.url.scheme == "https":
            raise httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate has expired")
        return httpx.Response(200, headers=HTML, text="<p>plain</p>")

    snap = _fetch(handler)
    assert "CERTIFICATE_VERIFY_FAILED" in snap.ssl_error
    assert snap.error is None
    assert snap.html == "<p>plain</p>"
    assert snap.final_url == "http://clinic.co.tz/"


def test_dns_error_is_unreachable():
    def handler(request):
        raise httpx.ConnectError("[Errno 11001] getaddrinfo failed")

    snap = _fetch(handler)
    assert snap.ssl_error is None
    assert "getaddrinfo" in snap.error
    assert not snap.reachable
    assert snap.http_redirects_to_https is None


def test_server_error_status_recorded():
    snap = _fetch(lambda r: httpx.Response(500, text="oops"))
    assert snap.status == 500 and not snap.reachable
    assert snap.html is None


def test_non_html_has_no_content():
    snap = _fetch(lambda r: httpx.Response(200, headers={"content-type": "application/pdf"},
                                           content=b"%PDF"))
    assert snap.reachable and snap.html is None


def test_blocked_by_robots_makes_no_page_request():
    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(200, text="User-agent: *\nDisallow: /\n")

    client = _client(handler)
    snap = fetch_site(client, "https://clinic.co.tz", RobotsChecker(client),
                      sleep=lambda s: None)
    assert snap.blocked_by_robots
    assert seen == ["/robots.txt"]
