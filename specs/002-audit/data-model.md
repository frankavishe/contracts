# Data Model: Website Audit

The existing tables (`company`, `run`) are unchanged.

## Audit (new table `audit`)
| field | type | notes |
|---|---|---|
| id | int PK | |
| company_id | int FK → company.id | indexed |
| run_id | int FK → run.id, nullable | |
| audited_at | datetime (UTC) | used for the staleness check |
| requested_url | str, nullable | the normalised website; null when there is no website |
| final_url | str, nullable | after redirects |
| http_status | int, nullable | status of the response used for content checks |
| error | str, nullable | e.g. `blocked by robots.txt`, a transport error, a PSI error |

## Signal (new table `signal`)
| field | type | notes |
|---|---|---|
| id | int PK | |
| company_id | int FK → company.id | |
| audit_id | int FK → audit.id | the audit that last detected it |
| code | str | one of the 7 codes below |
| severity | int | 1–10 |
| evidence | JSON (dict) | must not be empty |
| detected_at | datetime (UTC) | refreshed on every re-detection |

Constraint: `UNIQUE(company_id, code)`.

## Detector codes
| code | severity | evidence keys |
|---|---|---|
| no_website | 9 | source, maps_url |
| site_unreachable | 8 | url, status or error |
| ssl_invalid | 7 | url, error |
| no_https_redirect | 4 | url, final_url |
| slow_mobile | 6–8 | url, score, lcp_ms, fcp_ms, report_url |
| no_mobile_viewport | 5 | url |
| no_contact_or_booking | 5 | url, checked |

## Lifecycle
For a company that is due: an `audit` row is inserted, then the findings are synced to `signal`
(insert, update or delete). The company is not due again until `audit_stale_days` have passed,
unless `--force` is used.
