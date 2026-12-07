# Research: Website Audit

## R1. PageSpeed Insights API
- **Decision**: `GET https://www.googleapis.com/pagespeedonline/v5/runPagespeed` with
  `url`, `strategy=mobile`, `category=performance` and `key`. Read
  `lighthouseResult.categories.performance.score` (0–1, ×100) and
  `lighthouseResult.audits["largest-contentful-paint"].numericValue` and
  `["first-contentful-paint"].numericValue` (ms).
- The evidence stores a public report link (`https://pagespeed.web.dev/analysis?url=<url>&form_factor=mobile`),
  never the request URL, which contains the key.
- **Thresholds**: `slow_mobile` fires when score < 50 or LCP > 4000 ms, which is Google's "poor" LCP
  bound. Severity 8 if score < 30 or LCP > 8000. Severity 7 if score < 40 or LCP > 6000. Otherwise 6.
- **Timeout**: PSI runs Lighthouse remotely and can take 30 s or more, so it uses a 120 s timeout.
  A non-200 response raises `PageSpeedError`. That error is noted on the run but does not skip
  the company.
- **Alternatives**: Run Lighthouse locally (needs Chrome or Node, so it is deferred). Measure only
  TTFB with httpx (that does not reflect what mobile users experience).

## R2. Fetching strategy (SSL and HTTPS redirect)
- **Decision**: Normalise the stored website (a missing scheme becomes `https://`). Make two
  GETs, each following redirects:
  1. **main**: the normalised URL.
  2. **http probe**: the same host and path with `http://` (skipped when main is already http).
- If `main` raises an SSL or certificate `ConnectError`, the result is `ssl_invalid`. The content
  checks then use the http probe's page if it returned 2xx HTML.
- `site_unreachable` covers these cases: main fails with a non-SSL transport error and the probe
  also fails; or the readable response has status ≥ 400.
- `no_https_redirect` fires when the probe succeeds and its final URL scheme is `http`. A probe that
  fails on an SSL error means it did redirect to https, so the signal does not fire.
- SSL errors are recognised by the exception text (`CERTIFICATE_VERIFY_FAILED`, `SSL`,
  `certificate`), because httpx wraps `ssl.SSLError` in `ConnectError`.
- **Retries**: Site fetches use `request_with_retry(max_attempts=2)`. A broken site should not cost
  4 attempts and 7 s of backoff.
- **Body cap**: Only the first 1 MB of the body is decoded. Content checks run only for
  `text/html` or `application/xhtml+xml`.

## R3. robots.txt
- **Decision**: `RobotsChecker` fetches `scheme://host/robots.txt` once per host per run and feeds
  the text to `urllib.robotparser.RobotFileParser.parse`. Its rules follow RFC 9309:
  404 or another 4xx means allow all; 401 or 403 means disallow all, which is the conservative
  choice; 5xx means disallow all; a transport error means allow, and the main fetch then reports the
  failure.
- `can_fetch(USER_AGENT, url)` is checked for the main URL. When it is disallowed, no page fetch or
  PSI call is made. The audit row records `blocked by robots.txt` and no signals are produced.
  Existing signals for that company are kept, because there is no new evidence to replace them.
- Only the starting host's robots.txt is checked. Cross-domain redirect targets are not
  re-checked in this phase.

## R4. HTML checks
- **Decision**: One `html.parser.HTMLParser` subclass collects `<meta name=viewport>`, `<form>`
  tags and every `<a href>` with its text.
- Contact or booking counts as present if any of these is found: an `href` starting with `tel:` or
  `mailto:`; an `href` containing `wa.me`, `api.whatsapp.com` or `whatsapp.com/send`; a `<form>`;
  or a link whose href or text matches `book|booking|appointment|schedule|reserv|miadi` (miadi is
  Swahili for "appointments").
- **Alternatives**: BeautifulSoup would be nicer but is a new dependency for 30 lines of parsing.

## R5. Signal idempotency
- **Decision**: `UniqueConstraint(company_id, code)`. After each audit, the service loads the
  company's signals, updates the ones in the new findings (severity, evidence, audit_id,
  detected_at), inserts new ones and deletes the rest. One commit per company.
- When the audit was blocked by robots.txt or the company was skipped because of an error, signals
  are left untouched.

## R6. Staleness and selection
- **Decision**: Select companies with no `audit` row newer than `now - audit_stale_days`. Closed
  companies are excluded. Order by review_count descending (biggest leads first), then apply the
  limit. `--company ID` narrows the selection to that company. `--force` ignores staleness.

## R7. Run bookkeeping
- `Run(stage="audit")` reuses the existing columns: `found` holds the companies audited, `new` the
  signals inserted, `updated` the signals refreshed, `skipped` the companies that errored. `error`
  collects short per-company notes, including PSI errors, capped at 500 characters.
- The status is `success` unless an unexpected exception escapes the loop, which marks it `failed`.
