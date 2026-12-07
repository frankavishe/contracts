# Data Model: Conversion DOM Audit

The existing tables (`company`, `run`, `audit`, `signal`) keep their schemas. No migration is
needed: `create_all` adds the one new table.

## DomAudit (new table `dom_audit`)
| field | type | notes |
|---|---|---|
| id | int PK | |
| company_id | int FK → company.id | indexed |
| run_id | int FK → run.id, nullable | |
| basic_audit_id | int FK → audit.id | the qualifying basic audit (R8) |
| audited_at | datetime (UTC) | indexed; used for DOM staleness |
| requested_url | str | the URL handed to the browser (the basic audit's final URL, or its requested URL) |
| final_url | str, nullable | after redirects |
| http_status | int, nullable | main document response status |
| stack | JSON list[str] | detected platforms; `[]` = unknown |
| booking_provider | str, nullable | e.g. `Calendly`; `generic` for a booking link/form; null = none |
| has_whatsapp | bool, nullable | null when the page was not checked (error/blocked) |
| screenshot_path | str, nullable | relative path under the screenshot dir |
| error | str, nullable | `blocked by robots.txt`, `timeout`, `bot challenge`, browser error… |

## Signal (existing table, two new codes)
| code | severity | evidence keys |
|---|---|---|
| no_online_booking | 6 | url, final_url, dom_audit_id, screenshot, checked (providers + patterns) |
| no_whatsapp | 5 | url, final_url, dom_audit_id, screenshot, checked (markers) |

- `signal.audit_id` for these codes = `dom_audit.basic_audit_id` (R8).
- `screenshot` = path, or the literal `"unavailable"`, so evidence is never empty.

## Code ownership (R7)
| stage | owned codes |
|---|---|
| `audit` | no_website, site_unreachable, ssl_invalid, no_https_redirect, slow_mobile, no_mobile_viewport, no_contact_or_booking |
| `dom-audit` | no_online_booking, no_whatsapp |

A stage inserts, updates and deletes only the signals whose codes it owns.

## Run (existing)
`stage="dom-audit"`. `found` = companies checked, `new`/`updated` = signal counts,
`skipped` = companies with an error, `error` = per-company notes.

## Lifecycle
1. The company's latest `audit` row has a status `< 400` (eligible), and there is no `dom_audit`
   row within `dom_stale_days` (or `--force` is used).
2. robots.txt is disallowed → a `dom_audit` row is written with an error, and signals are kept.
3. A render error or timeout → a `dom_audit` row is written with an error, signals are kept, and
   the company counts as skipped.
4. Otherwise → a `dom_audit` row is written with its facts, and the DOM signals are synced
   (insert, update or delete, owned codes only).
