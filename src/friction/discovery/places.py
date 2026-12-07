"""Google Places API (New) Text Search client."""

from dataclasses import dataclass

import httpx

from friction.net import Pacer, request_with_retry

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
MAX_RESULTS = 60
PAGE_SIZE = 20
FIELD_MASK = ",".join([
    "places.id", "places.displayName", "places.formattedAddress", "places.primaryType",
    "places.primaryTypeDisplayName", "places.nationalPhoneNumber",
    "places.internationalPhoneNumber", "places.websiteUri", "places.rating",
    "places.userRatingCount", "places.googleMapsUri", "places.businessStatus",
    "places.location", "nextPageToken",
])


class PlacesError(RuntimeError):
    """Raised when the Places API returns a non-success response."""


@dataclass
class PlaceResult:
    place_id: str
    name: str
    address: str | None = None
    category: str | None = None
    phone: str | None = None
    website: str | None = None
    rating: float | None = None
    review_count: int = 0
    maps_url: str | None = None
    business_status: str | None = None
    lat: float | None = None
    lng: float | None = None

    @classmethod
    def from_api(cls, p: dict) -> "PlaceResult | None":
        place_id = p.get("id")
        name = (p.get("displayName") or {}).get("text")
        if not place_id or not name:
            return None
        loc = p.get("location") or {}
        return cls(
            place_id=place_id,
            name=name,
            address=p.get("formattedAddress"),
            category=(p.get("primaryTypeDisplayName") or {}).get("text") or p.get("primaryType"),
            phone=p.get("internationalPhoneNumber") or p.get("nationalPhoneNumber"),
            website=p.get("websiteUri"),
            rating=p.get("rating"),
            review_count=p.get("userRatingCount") or 0,
            maps_url=p.get("googleMapsUri"),
            business_status=p.get("businessStatus"),
            lat=loc.get("latitude"),
            lng=loc.get("longitude"),
        )


@dataclass
class Page:
    results: list[PlaceResult]
    invalid: int  # places missing id/name


class PlacesClient:
    def __init__(self, client: httpx.Client, api_key: str, pacer: Pacer | None = None):
        self._client = client
        self._api_key = api_key
        self._pacer = pacer

    def iter_pages(self, keyword: str, location: str, *, limit: int = MAX_RESULTS,
                   region: str | None = "tz"):
        """Yield pages of results for '<keyword> in <location>' until limit/no more pages."""
        limit = max(0, min(limit, MAX_RESULTS))
        fetched = 0
        token: str | None = None
        while fetched < limit:
            body: dict = {
                "textQuery": f"{keyword} in {location}",
                "pageSize": min(PAGE_SIZE, limit - fetched),
                "languageCode": "en",
            }
            if region:
                body["regionCode"] = region
            if token:
                body["pageToken"] = token
            resp = request_with_retry(
                self._client, "POST", SEARCH_URL, pacer=self._pacer, json=body,
                headers={"X-Goog-Api-Key": self._api_key, "X-Goog-FieldMask": FIELD_MASK},
            )
            if resp.status_code != 200:
                raise PlacesError(_error_message(resp))
            data = resp.json()
            raw = data.get("places", [])[: limit - fetched]
            parsed = [PlaceResult.from_api(p) for p in raw]
            results = [r for r in parsed if r]
            fetched += len(raw)
            yield Page(results=results, invalid=len(parsed) - len(results))
            token = data.get("nextPageToken")
            if not token or not raw:
                break


def _error_message(resp: httpx.Response) -> str:
    try:
        err = resp.json().get("error", {})
        msg = err.get("message") or resp.text
        status = err.get("status", "")
    except ValueError:
        msg, status = resp.text, ""
    return f"Places API error {resp.status_code} {status}: {msg[:300]}".strip()
