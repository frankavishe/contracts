# Research: Lead Scoring and Export

All decisions were made from the spec, the constitution and the existing code. No NEEDS
CLARIFICATION items remain.

## R1. Score formula
- **Decision**: The score is the sum of the severities of the company's current signals. An overlap
  table, `OVERLAP_GROUPS = (frozenset({"no_contact_or_booking", "no_online_booking"}),)`, makes the
  signals of one group count once, at the highest severity in that group. The contributing codes are
  ordered by severity desc, then code. A company without signals scores 0.
- **Rationale**: It is easy to explain to a client and to check by hand. More problems and more
  serious problems both raise the score. The two booking codes come from different stages (002
  static HTML, 003 rendered page) and describe the same pitch, so counting both would inflate
  service businesses.
- **Alternatives considered**: Max severity only (it hides companies with many medium problems).
  Weighted sums or rating and review boosts (they are harder to explain, and the spec keeps reviews
  for tie-breaks only). Normalising to 0–100 (it adds nothing for ranking).
- **Note**: `no_website` (9) usually stands alone, because a company without a website gets no
  other audit signals. It therefore ranks below a reachable site with several problems. That is
  accepted: both are strong leads, and the export shows the codes.

## R2. Store scores, don't compute them on the fly
- **Decision**: A `lead_score` table holds one row per company, upserted by `run_scoring`.
- **Rationale**: The constitution names `score` as a separate, recorded pipeline stage. Phase 5's
  dashboard can read the stored scores without importing the scoring logic. `scores` can list the
  ranking quickly.
- **Alternatives considered**: Computing on demand in `export` only (no stage record and no listing).
  A column on `company` (it mixes discovery data with derived data).

## R3. Template drafts
- **Decision**: `SENTENCES` maps each known code to a small function `evidence -> str`. Drafts are:
  a greeting with the company name, one sentence per contributing code in score order, a fixed offer
  sentence, and the sign-off `[Your name]`. An unknown code uses
  `"My audit flagged an issue on your site ({code})."`. A missing evidence value drops that clause,
  never invents one.
- **Rationale**: Every claim maps to one stored signal (Principle II, FR-007). No external service,
  no cost, deterministic tests.
- **Alternatives considered**: An LLM (an external call, it could invent claims, its tests are not
  deterministic). Jinja templates (overkill for 9 sentences; VI).
- **Evidence used per code** (from `audit/detectors.py` and `dom/detectors.py`):

  | Code | Sev | Evidence cited |
  |---|---|---|
  | `no_website` | 9 | `maps_url` ("your Google listing … has no website") |
  | `site_unreachable` | 8 | `url` + `status` or `error` |
  | `ssl_invalid` | 7 | `url` + `error` |
  | `slow_mobile` | 6–8 | `url`, `lcp_ms` as `x.x s`, `score` /100 |
  | `no_online_booking` | 6 | `final_url` or `url` |
  | `no_mobile_viewport` | 5 | `url` |
  | `no_contact_or_booking` | 5 | `url` |
  | `no_whatsapp` | 5 | `final_url` or `url` |
  | `no_https_redirect` | 4 | `url` |

## R4. CSV encoding and quoting
- **Decision**: `csv.writer` with `QUOTE_MINIMAL` and `lineterminator="\r\n"`, file opened with
  `newline=""` and `encoding="utf-8-sig"`.
- **Rationale**: The BOM makes Excel read UTF-8 (Swahili and other non-ASCII names) correctly.
  Quoting keeps commas, quotes and the multi-line draft in one cell (SC-005).
- **Alternatives considered**: Plain UTF-8 (Excel on Windows misreads it). XLSX (a new dependency).

## R5. Formula injection
- **Decision**: `safe_cell(value)` prefixes `'` to any string that starts with `=`, `+`, `-`, `@`,
  a tab or a carriage return (the OWASP CSV-injection rule). Numbers are written as they are.
- **Rationale**: Business names, addresses and websites come from third parties. A side effect is
  that phone numbers like `+255 …` show as text, which is what the user wants anyway.
- **Alternatives considered**: Stripping the characters (it changes the data). No guard (unsafe).

## R6. Export re-scores first
- **Decision**: `run_export` calls `run_scoring` (its own `score` run) before reading the ranking.
- **Rationale**: The file never shows outdated scores (US3-4), and the user only needs one command
  (SC-004). Scoring is cheap (R1, one query).

## R7. Ranking order and filters
- **Decision**: `ORDER BY score DESC, review_count DESC, company.id ASC`. Only companies that are not
  permanently closed and have `score >= min_score` (default 1) are ranked. The rank is the 1-based
  position in that list.
- **Rationale**: This follows the spec (US1-4). A closed company's existing score row is deleted
  during scoring, so it can never be ranked.
