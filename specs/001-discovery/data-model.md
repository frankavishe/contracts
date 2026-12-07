# Data Model: Lead Discovery

## Company (table `company`)
| Field | Type | Notes |
|---|---|---|
| id | int PK | autoincrement |
| place_id | str, unique, indexed | Places `id`, the natural key used for upserts |
| name | str | `displayName.text` (required) |
| address | str? | `formattedAddress` |
| category | str? | `primaryTypeDisplayName.text`, falling back to `primaryType` |
| phone | str? | `internationalPhoneNumber`, falling back to `nationalPhoneNumber` |
| website | str? | `websiteUri`. Empty means "no website", which becomes a signal in phase 2 |
| rating | float? | 1.0–5.0 |
| review_count | int | `userRatingCount`, default 0 |
| maps_url | str? | `googleMapsUri` |
| business_status | str? | OPERATIONAL / CLOSED_TEMPORARILY / CLOSED_PERMANENTLY |
| lat, lng | float? | `location.latitude/longitude` |
| source_query | str | the query that first found the company |
| first_seen_at | datetime (UTC) | set on insert |
| last_seen_at | datetime (UTC) | updated on every re-discovery |

Validation: `place_id` and `name` must be non-empty. A place without them is skipped and counted
as an error.

## Run (table `run`)
| Field | Type | Notes |
|---|---|---|
| id | int PK | |
| stage | str | `discover` (later phases add `audit`, `pagespeed` and others) |
| query | str? | keyword |
| location | str? | |
| started_at / finished_at | datetime | |
| found / new / updated | int | counts |
| status | str | `running` changes to `success` or `failed` |
| error | str? | message only, never secrets |

State transitions: when a run is created its status is `running`. Normal completion sets
`success`. An exception sets `failed`, and the companies already upserted are kept, because the
work is committed page by page.
