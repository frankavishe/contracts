import json

import httpx
import pytest

from friction.discovery.places import FIELD_MASK, PlacesClient, PlacesError
from friction.net import make_client

from .conftest import load_fixture


def make_places(responses):
    requests = []

    def handler(request):
        requests.append(request)
        status, body = responses[len(requests) - 1]
        return httpx.Response(status, json=body)

    http = make_client(transport=httpx.MockTransport(handler))
    return PlacesClient(http, "SECRET"), requests


def test_paginates_and_parses():
    client, reqs = make_places([(200, load_fixture("places_page1.json")),
                                (200, load_fixture("places_page2.json"))])
    pages = list(client.iter_pages("clinic", "Dar es Salaam"))
    assert len(pages) == 2
    assert [r.place_id for r in pages[0].results] == ["P1", "P2"]
    assert pages[0].invalid == 1
    p1 = pages[0].results[0]
    assert p1.website == "http://sunrise-clinic.example"
    assert p1.review_count == 312 and p1.rating == 4.6
    assert p1.category == "Medical clinic" and p1.lat == -6.77
    p2 = pages[0].results[1]
    assert p2.website is None and p2.phone == "0754 222 222" and p2.category == "dentist"

    first = json.loads(reqs[0].content)
    assert first["textQuery"] == "clinic in Dar es Salaam"
    assert first["regionCode"] == "tz" and "pageToken" not in first
    assert reqs[0].headers["X-Goog-FieldMask"] == FIELD_MASK
    assert reqs[0].headers["X-Goog-Api-Key"] == "SECRET"
    assert json.loads(reqs[1].content)["pageToken"] == "TOKEN2"


def test_respects_limit():
    client, reqs = make_places([(200, load_fixture("places_page1.json"))])
    pages = list(client.iter_pages("clinic", "Dar es Salaam", limit=2))
    assert len(reqs) == 1
    assert json.loads(reqs[0].content)["pageSize"] == 2
    assert [r.place_id for r in pages[0].results] == ["P1", "P2"]


def test_error_raises_without_leaking_key():
    body = {"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "API key not valid"}}
    client, _ = make_places([(403, body)])
    with pytest.raises(PlacesError) as exc:
        list(client.iter_pages("clinic", "Dar"))
    assert "PERMISSION_DENIED" in str(exc.value)
    assert "SECRET" not in str(exc.value)


def test_empty_results():
    client, _ = make_places([(200, {})])
    pages = list(client.iter_pages("zzz", "nowhere"))
    assert len(pages) == 1 and pages[0].results == []
