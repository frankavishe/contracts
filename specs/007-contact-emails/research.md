# Research: Contact Email Extraction

## R1. Where to extract
- **Decision**: In the `audit` stage, from `SiteSnapshot.html` (the httpx-fetched home page), plus one
  contact page.
- **Rationale**: The page is already fetched politely, so the home page costs nothing extra. Most
  small-business sites put the address in static HTML.
- **Alternatives**: `dom-audit` (rendered DOM) catches script-injected addresses but needs Playwright
  and only runs on reachable sites later. Left out of scope by the spec.

## R2. Parsing addresses
- **Decision**: A small `HTMLParser` subclass with `convert_charrefs=True` (decodes `&#64;` and
  `&amp;`). It collects `<a href="mailto:…">` hrefs and visible text, ignoring data inside `script`,
  `style`, `noscript`, `template` and `svg`. HTML comments never reach `handle_data`. Mailto: strip
  the scheme, drop `?…`, `unquote` (`%40`), split on `,` and `;`. Text: regex
  `[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}`, run over the joined
  visible text.
- **Rationale**: Same parser approach as `audit/detectors.py`. No new dependency.
- **Alternatives**: BeautifulSoup (new dependency, not needed); a regex over raw HTML (would pick up
  addresses in scripts and asset names).

## R3. Normalising and filtering
- **Decision**: `normalize_email(raw)` strips whitespace and surrounding punctuation (`.,;:()<>[]"'`),
  lowercases, requires one `@`, a local part and a dotted domain with a 2–24 letter TLD, ≤254
  characters, and then rejects:
  - TLDs that are asset extensions (`png jpg jpeg gif svg webp avif bmp ico css js json woff woff2
    ttf eot otf mp4 webm pdf`), which catches `logo@2x.png`;
  - domains `example.com/.org/.net`, `domain.com`, `email.com`, `test.com`, `yourdomain.com`,
    `sentry.io` and anything ending in `.sentry.io`, `wixpress.com` and its subdomains;
  - local parts `noreply`, `no-reply`, `donotreply`, `do-not-reply`.
- **Rationale**: FR-003/FR-004. A short, explicit list is easy to test and extend.

## R4. Contact page and ranking
- **Decision**: `find_contact_link(html, page_url)` reuses `parse_page(html).links`. It resolves each
  href with `urljoin`, keeps http(s) links whose host equals the page host (ignoring a leading
  `www.`), drops fragments, skips the page itself, and returns the first whose path or link text
  matches `contact|kontakt|wasiliana` (case-insensitive).
  `rank_emails(hits, site_url, home_url)` dedupes by address, keeping the best hit, and sorts by
  (own domain? 0:1, mailto? 0:1, home page? 0:1, first-seen index), then keeps 20. "Own domain" = the
  address domain equals the site host without `www.`, or ends with `.` + it.
- **Rationale**: FR-002, FR-006, FR-007, FR-016. Deterministic and testable.

## R5. Fetching the contact page
- **Decision**: In `Auditor.audit`, only when `snap.html` is set: check `self.robots.allowed(url)`
  (when a checker is configured), then `request_with_retry(self.client, "GET", url, pacer=self.pacer,
  max_attempts=2, sleep=self.sleep, follow_redirects=True)`. Use the body only for a 2xx HTML
  response, read up to `MAX_BYTES`. On `httpx.HTTPError`, a non-2xx status or a robots block,
  record a note `contact page <url>: <reason>` and keep the home page results.
- **Rationale**: Same rules as the home page fetch (Principle I). One page at most (SC-004).
  Failures don't affect signals (FR-010).

## R6. Storing results
- **Decision**: `sync_emails(session, company_id, audit_id, hits)` deletes the lead's rows, flushes,
  and inserts the ranked hits with `rank` 0..n-1, in the same commit as the audit row. It runs for
  every audited lead, so a lead with no site, an unreachable site or a robots block ends with no
  addresses (FR-008). The run's `error` notes gain contact-page notes. No new `Run` columns: the
  CLI summary's `emails=<n>` comes from `count_run_emails(session, run_id)`, which counts
  `contact_email` rows whose audit belongs to the run.
- **Rationale**: Delete-and-insert is the simplest way to "replace without duplicates". The unique
  constraint guards it.

## R7. Using the addresses
- **Decision**: `found_emails(session, cid)` returns rows ordered by rank; `best_email` returns the
  first or `None`. Dashboard prefill: `last_recipient(...) or best.address or ""` (Phase 6 FR-010
  keeps priority). `friction send`: `--to` optional; if omitted use `best_email`, print
  `To address found on <source_url> (<method>).` before the message, exit 2 with
  `No contact email found for this lead. Use --to.` when there is none.
  `friction emails [--company ID]`: a Rich table like `signals`.
- **Rationale**: Spec FR-011 to FR-014. All Phase 6 checks still run in `prepare()`.
