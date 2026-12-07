import httpx

from friction.audit.robots import RobotsChecker


def _checker(handler):
    calls = []

    def wrapped(request):
        calls.append(str(request.url))
        return handler(request)

    return RobotsChecker(httpx.Client(transport=httpx.MockTransport(wrapped))), calls


def test_disallow_and_allow_paths():
    checker, _ = _checker(lambda r: httpx.Response(
        200, text="User-agent: *\nDisallow: /private\n"))
    assert checker.allowed("https://a.co.tz/")
    assert not checker.allowed("https://a.co.tz/private/page")


def test_disallow_all():
    checker, _ = _checker(lambda r: httpx.Response(200, text="User-agent: *\nDisallow: /\n"))
    assert not checker.allowed("https://a.co.tz/")


def test_missing_robots_allows():
    checker, _ = _checker(lambda r: httpx.Response(404))
    assert checker.allowed("https://a.co.tz/")


def test_forbidden_robots_disallows():
    checker, _ = _checker(lambda r: httpx.Response(403))
    assert not checker.allowed("https://a.co.tz/")


def test_transport_error_allows():
    def boom(request):
        raise httpx.ConnectError("no route")

    checker, _ = _checker(boom)
    assert checker.allowed("https://a.co.tz/")


def test_cached_per_host():
    checker, calls = _checker(lambda r: httpx.Response(200, text=""))
    checker.allowed("https://a.co.tz/")
    checker.allowed("https://a.co.tz/x")
    checker.allowed("https://b.co.tz/")
    assert calls == ["https://a.co.tz/robots.txt", "https://b.co.tz/robots.txt"]
