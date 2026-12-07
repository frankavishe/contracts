# friction — Friction-Spotting Lead Scraper

Finds businesses with measurable digital gaps (no website, slow mobile pages, no online booking, …)
and turns them into evidence-backed leads. Built with GitHub Spec Kit in small phases. See `specs/`
and `.specify/memory/constitution.md`.

## Setup
```powershell
uv sync
Copy-Item .env.example .env   # set GOOGLE_PLACES_API_KEY (Places API (New) enabled)
                              # optional: PAGESPEED_API_KEY (PageSpeed Insights API enabled)
uv run pytest
```

## Usage (Phase 1 — discovery)
```powershell
uv run friction discover clinic --location "Dar es Salaam" --limit 5
uv run friction leads
uv run friction runs
```

## Usage (Phase 2 — audit)
```powershell
uv run friction audit -n 20              # skips leads audited in the last 7 days
uv run friction audit --company 12 --force
uv run friction signals                  # highest severity first
uv run friction signals --code slow_mobile
```
Signals, each with stored evidence: `no_website` (9), `site_unreachable` (8), `ssl_invalid` (7),
`slow_mobile` (6–8, needs `PAGESPEED_API_KEY`), `no_mobile_viewport` (5),
`no_contact_or_booking` (5), `no_https_redirect` (4). robots.txt is honoured.

## Usage (Phase 3 — conversion DOM audit)
```powershell
uv run playwright install chromium         # one-time browser setup
uv run friction dom-audit -n 10            # leads whose last audit reached the site
uv run friction dom-audit --company 12 --force --timeout 30
uv run friction dom-audits                 # stack, booking provider, WhatsApp per lead
uv run friction signals --code no_online_booking
```
Renders each home page in headless Chromium (mobile viewport), so booking widgets and WhatsApp
buttons added by scripts are seen. Signals: `no_online_booking` (6; checks Calendly,
SimplyBook.me, Setmore, Acuity, Fresha, Square Appointments, Booksy, booking links and date forms)
and `no_whatsapp` (5). The site platform (WordPress, Wix, Shopify, …) is stored on the DOM audit,
not as a signal. A screenshot per page goes to `screenshots/`. Each stage only adds or removes its
own signal codes, so `audit` and `dom-audit` can be re-run in any order.
Settings: `FRICTION_DOM_TIMEOUT` (20), `FRICTION_DOM_STALE_DAYS` (7),
`FRICTION_SCREENSHOT_DIR` (`screenshots`).

## Usage (Phase 4 — scoring and export)
```powershell
uv run friction score                      # score every open lead from its signals
uv run friction scores -n 20               # ranking, highest score first
uv run friction export -n 50               # exports\leads-<date>.csv, re-scores first
uv run friction export -o leads.csv --min-score 10
```
Score = sum of signal severities, where `no_contact_or_booking` and `no_online_booking` count once
(at the higher severity). Ties go to the business with more reviews. The CSV (UTF-8 with BOM, opens
in Excel) has: rank, company_id, name, category, address, phone, website, maps_url, rating,
review_count, score, codes, problems, draft, status, note (phase 5). Each draft line cites one stored signal and its
evidence. Nothing is sent: review and personalise drafts yourself. Cells starting with `=`, `+`,
`-` or `@` get a `'` prefix so spreadsheets do not run them as formulas.
Settings: `FRICTION_EXPORT_DIR` (`exports`).

## Usage (Phase 5 — review dashboard)
```powershell
uv run friction dashboard                  # http://127.0.0.1:8000 (Ctrl+C to stop)
uv run friction dashboard --port 8080
```
A local web page for working through the ranked leads. The list uses the same ranking as `scores`
and filters by minimum score, signal code and review status. Each lead's page shows its public
details, every signal with its stored evidence, the conversion-audit platform, booking provider,
WhatsApp check and screenshot, and the outreach draft. Set a status per lead (`new`, `to_contact`,
`contacted`, `rejected`) with a note, and edit the draft (save it empty to restore the generated
one). Re-scoring keeps your decisions. "Download CSV" (and `friction export`) adds `status` and
`note` columns, uses your edited drafts and leaves out rejected leads.
The dashboard has no login and binds to `127.0.0.1` by default; it warns if you bind elsewhere.
Forms posted from other sites are refused, and screenshots are served only from
`FRICTION_SCREENSHOT_DIR`. It makes no outbound requests and sends nothing: copy drafts into your
own email or WhatsApp after reviewing them.

## Phases
1. `001-discovery`: Google Places discovery into SQLite ✅
2. `002-audit`: website, SSL, mobile speed and contact checks ✅
3. `003-conversion-dom`: JS booking widgets, WhatsApp and stack detection with Playwright ✅
4. `004-scoring-export`: ranked CSV with outreach drafts ✅
5. `005-dashboard`: local review UI with status, notes and draft editing ✅
