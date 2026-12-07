import httpx

from friction.net import USER_AGENT, Pacer, make_client, request_with_retry


def _client(statuses):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(statuses[len(calls) - 1])

    return make_client(transport=httpx.MockTransport(handler)), calls


def test_retries_429_then_succeeds():
    client, calls = _client([429, 503, 200])
    sleeps = []
    resp = request_with_retry(client, "GET", "https://x.test", sleep=sleeps.append)
    assert resp.status_code == 200
    assert len(calls) == 3
    assert sleeps == [1.0, 2.0]


def test_does_not_retry_403():
    client, calls = _client([403])
    resp = request_with_retry(client, "GET", "https://x.test", sleep=lambda s: None)
    assert resp.status_code == 403
    assert len(calls) == 1


def test_gives_up_after_max_attempts():
    client, calls = _client([500] * 4)
    resp = request_with_retry(client, "GET", "https://x.test", sleep=lambda s: None)
    assert resp.status_code == 500
    assert len(calls) == 4


def test_generic_user_agent():
    client, calls = _client([200])
    request_with_retry(client, "GET", "https://x.test")
    assert calls[0].headers["User-Agent"] == USER_AGENT


def test_pacer_waits_min_interval():
    t = [0.0]
    sleeps = []
    pacer = Pacer(1.0, sleep=lambda s: (sleeps.append(s), t.__setitem__(0, t[0] + s)),
                  clock=lambda: t[0])
    pacer.wait()
    t[0] += 0.25
    pacer.wait()
    assert sleeps == [0.75]
