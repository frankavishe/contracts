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
evidence. The export sends nothing: review and personalise drafts yourself. Cells starting with `=`, `+`,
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
`FRICTION_SCREENSHOT_DIR`. Apart from the confirmed emails of Phase 6, it makes no outbound
requests.

## Usage (Phase 6 — manual outreach sending)
```powershell
uv run friction send --company 12 --to owner@example.co.tz            # shows the message, asks y/N
uv run friction send --company 12 --to owner@example.co.tz --subject "Your booking page" --yes
```
In the dashboard, open a lead whose status is `to_contact`, enter the recipient and the subject,
and press "Send…". The recipient is prefilled with the last address you emailed, or else with the
best contact email found on the lead's website (Phase 7). A confirmation page shows the exact message: your draft, your signature and
an opt-out line. Nothing is sent until you press "Confirm and send". On success the lead becomes
`contacted`. Mark it `replied` when the business answers. Every attempt, sent or failed, is kept
in the lead's message history and recorded as a `send` run (`friction runs`).

Safety rails (constitution v1.1.0, Principle IV):
- Emails go one lead at a time, only after you confirm. There is no bulk sending, scheduling or
  automation.
- A second email to the same lead needs "Send again" (`--again` in the CLI).
- At most `FRICTION_SEND_DAILY_CAP` successful sends per UTC day (default 20, 0 = no cap).
- A failed send keeps the status, and its error is shown. The password is never shown or logged.

Settings, in `.env` (see `.env.example`): `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_SECURITY`
(`starttls` | `ssl` | `none`), `SMTP_USER`, `SMTP_PASSWORD` (use an app password), `SMTP_FROM`,
`SMTP_FROM_NAME`, `SMTP_POSTAL_ADDRESS` (optional, added to the signature). Without them, sending
is disabled and the page names the missing settings. To try it locally, run
`uv run --with aiosmtpd python -m aiosmtpd -n -l localhost:1025` with `SMTP_SECURITY=none` and
`SMTP_PORT=1025`.

You are responsible for following the anti-spam and privacy rules that apply to you. Honour every
opt-out by adding the address to the suppression list (Phase 8); sends to a suppressed address are
refused. Marking the lead `rejected` stops sends to that lead only.

## Usage (Phase 7 — contact emails)
```powershell
uv run friction audit --force -n 50        # re-audit older leads to collect their emails
uv run friction emails                     # all stored addresses, best first per lead
uv run friction emails --company 12
uv run friction send --company 12          # no --to: uses the lead's best found email
```
`friction audit` now also collects public contact emails from the lead's own website: `mailto:`
links and addresses written in the visible text of the home page, plus at most one same-site page
whose link mentions "contact" (also `kontakt`, `wasiliana`). That page is skipped when robots.txt
disallows it. If it fails, the home page results are kept and the reason appears in the run notes.
Scripts, styles, comments and obfuscated forms (`info [at] x`) are ignored. Image and asset names
(`logo@2x.png`), placeholder domains (`example.com`, reserved TLDs such as `.example`, Sentry/Wix
tracking addresses) and no-reply addresses are dropped.

Each address is stored with its evidence: the page it was found on and the method (`mailto` or
`text`). Up to 20 per lead are ranked: the site's own domain first, then `mailto` before text,
then the home page before the contact page. Each audit replaces the lead's stored addresses.
Emails are not signals and do not change scores. The audit summary shows `emails=<n>`.

`friction send` without `--to` uses the best found email and prints where it was found. When there
is none, it exits with code 2. `--to` always wins. The lead page in the dashboard has a "Contact
emails" section, and the send form's recipient is prefilled: the last recipient first, then the
best found email. Suppressed addresses (Phase 8) are skipped in both.

## Usage (Phase 8 — suppression list)
```powershell
uv run friction suppress add info@clinic.co.tz --reason opt_out --note "asked by reply" --company 12
uv run friction suppress add spa.co.tz            # a whole domain and its subdomains
uv run friction suppress list
uv run friction suppress remove spa.co.tz
```
The suppression list holds addresses and domains that must never be emailed again: opt-outs,
bounces or your own "do not contact". Every send checks it, in the dashboard and in
`friction send`, both before the confirmation page and again at the moment of sending. A refused
send stores nothing.

- An address entry blocks only that address, in any letter case. A `mailto:` prefix and `?subject`
  are removed when you add one.
- A domain entry blocks the domain and all its subdomains: `spa.co.tz` blocks `a@spa.co.tz` and
  `a@mail.spa.co.tz`, not `a@notspa.co.tz`. Enter the bare domain: `www.` prefixes and web addresses
  are refused, so you always see exactly what is blocked. Adding a shared mail service such as
  `gmail.com` is allowed, with a warning that it blocks every business using it.
- Reasons are `opt_out`, `bounce` and `manual` (the CLI default). Notes are optional, up to 500
  characters. Adding a value that is already on the list changes nothing.
- On a lead's dashboard page each found email and the last recipient has a "Suppress" button
  (reason `opt_out` preselected), or shows `suppressed (<reason>)`. The "Suppression list" page
  lists every entry with the lead it came from, and lets you add and remove entries. Removing an
  entry deletes it: the address can be emailed again.
- `friction emails` shows a `suppressed` column. The recipient prefill and `friction send` without
  `--to` skip suppressed addresses; if every found address is suppressed, `send` asks for `--to`.
- Marking a lead `rejected` does not add anything to the list, and the list never changes lead
  statuses, scores, signals, found emails or the message history.
- Since Phase 9, `friction inbox check` (or "Check inbox" in the dashboard) also adds `bounce` and
  `opt_out` entries, linked to their lead, from hard bounces and opt-out replies.

## Usage (Phase 9 — inbox intake)
```powershell
uv run friction inbox check                   # read new messages since the first sent email
uv run friction inbox check --since 2026-12-01 --limit 100
uv run friction inbox list                    # matched messages, newest first
uv run friction inbox list --company 12 -n 20
```
Settings in `.env` (never committed):
```
IMAP_HOST=imap.example.com
IMAP_PORT=993
IMAP_SECURITY=ssl          # ssl | starttls (TLS is required; certificates are verified)
IMAP_USER=you@example.com
IMAP_PASSWORD=...          # an app password; never printed or stored
IMAP_FOLDER=INBOX
```
The intake reads the outreach mailbox and records what came back. It runs only when you start it.

- **Read-only.** The folder is opened read-only and messages are fetched with `BODY.PEEK[]`, so
  nothing is marked read, flagged, moved or deleted, and nothing is ever sent.
- **Matching.** A message is linked to a sent email by threading first (`In-Reply-To`,
  `References`, or the original attached to a bounce), then by address: the failed recipient for a
  bounce, or the sender for anything else. Each sent email now stores its `Message-ID` for this.
  Messages that match no sent email (newsletters and so on) are recorded only by their key, run
  and time.
- **Kinds.** `bounce` (a permanent failure: DSN status `5.x.x`, or a mailer-daemon text naming
  "user unknown", "does not exist" and the like), `soft_bounce` (`4.x.x`, delayed), `auto_reply`
  (`Auto-Submitted`, `X-Autoreply`, or an "Out of Office" style subject), `opt_out`, and `reply`.
- **Suppression.** A hard bounce adds the failed address (reason `bounce`, the DSN status and the
  date in the note). An opt-out adds the sender and, when a colleague answered, the address we
  wrote to (reason `opt_out`). Only addresses are added, never domains. Soft bounces,
  auto-replies and ordinary replies add nothing; an address already on the list is left as it is.
- **Opt-out rules.** Only the reply's own words count: quoted text (`>` lines, "On … wrote:",
  "-----Original Message-----", a forwarded `From:`/`Sent:` block) and the signature after `-- `
  are cut first, so our own 'reply "no thanks"' line in a quote never counts. The phrases are
  "no thanks", "no thank you", "unsubscribe", "remove me", "not interested", "do not contact" and
  "don't contact". "stop" counts only as the whole first line ("STOP", "Stop."), so "please stop
  by our office" is a normal reply.
- **Once only.** Each message is handled once, by its `Message-ID` (or a fingerprint of From,
  Date and Subject when it has none). A second check reports everything as already processed.
  Each check is an `inbox` run in `friction runs`; a mailbox error marks the run failed, keeps the
  messages already handled, and exits 2 with `Inbox check failed: …`.
- **Lead status never changes on its own.** A lead page shows an "Inbox" section, and a
  "Reply received … UTC from …" notice above "Mark replied" when a `contacted` lead has a reply
  newer than its last sent email. Marking it replied stays your decision.
- The dashboard's `/inbox` page ("Inbox" in the header) has the "Check inbox" button, the summary
  of the last check and the newest 100 matched messages with links to their leads.

## Usage (Phase 10 — follow-ups)
```powershell
uv run friction inbox check                   # first, so leads that answered drop out
uv run friction follow-ups                    # contacted leads that are due, longest-waiting first
uv run friction follow-up --company 12        # shows the exact message, asks before sending
uv run friction follow-up --company 12 --subject "Re: One more thing" --yes
```
- **Due** means: the lead is `contacted` and not closed, its last email went out at least
  `FRICTION_FOLLOW_UP_DAYS` days ago (default 5), it has had fewer than
  `FRICTION_MAX_FOLLOW_UPS` follow-ups (default 1; 0 turns follow-ups off), no reply, opt-out or
  hard bounce has been recorded since its first email, and the address is not suppressed.
  Auto-replies and soft bounces do not count as answers. A new "send again" email starts a new
  conversation.
- **One confirmed message at a time.** A follow-up goes to the same address as the last email,
  as a reply in the same thread (`Re:` subject, `In-Reply-To` and `References`). It is shown in
  full before you press "Confirm and send". Nothing is sent on its own, in bulk or on a schedule
  (constitution v1.2.0).
- The body is the lead's follow-up draft (generated from the first email's date and the lead's
  signals, or your edited text) plus the usual signature and opt-out line. Edit it in the lead
  page's "Follow-up" section; save it empty to restore the generated one.
- Each attempt is stored in the lead's message history (marked `follow-up`) and recorded as a
  `follow_up` run. Follow-ups count toward `FRICTION_SEND_DAILY_CAP`. A failed attempt does not
  use up the limit. The lead stays `contacted`.
- The dashboard's `/follow-ups` page ("Follow-ups" in the header) lists the due leads with links
  to their "Follow-up" section.

## Usage (dashboard pipeline — find leads with buttons)
Open "Find leads" in the dashboard header (`/pipeline`) to run the pipeline without the CLI:

- **Find new leads**: enter a business category (`clinic`, `dentist`, `spa`, …), a location and how
  many businesses to find (1–60). It runs discover → audit → conversion audit → score in a row.
- **Run one stage**: Discover, Audit websites, Conversion audit or Score on their own. "Leads per
  stage" (1–200) limits the audits; tick "Re-check recently audited leads" for `--force`.
- Stages run in the background, one job at a time. The page refreshes every 3 seconds while a job
  runs and shows progress ("4 of 20") and each step's result line, the same as the CLI prints. A
  failed step stops the job and shows its error. **Stop** ends the job after the current lead (or
  results page): work done so far is kept and the run is marked `stopped`.
- **What's left** counts the leads due for a website audit and the reachable sites due for the
  conversion audit, each with a button to process them. The conversion audit runs a browser inside
  the dashboard, so it goes in batches of 10.
- The last 15 runs are listed below (as in `friction runs`). When the dashboard starts it marks
  runs still `running` from a closed program (Ctrl+C, a crash) as `interrupted`.
- The Leads page has a **Search** filter: the discovery search that found each lead, such as
  `dentist in dar es salaam`, ignoring letter case.
- Discovery needs `GOOGLE_PLACES_API_KEY`; the `slow_mobile` check needs `PAGESPEED_API_KEY`; the
  conversion audit needs Chromium (`uv run playwright install chromium`). The page names any
  missing key.
- The dashboard makes these outbound requests (Google Places, PageSpeed, the leads' websites) only
  when you press a button. Nothing is emailed from that page. The CLI commands work as before.

## Phases
1. `001-discovery`: Google Places discovery into SQLite ✅
2. `002-audit`: website, SSL, mobile speed and contact checks ✅
3. `003-conversion-dom`: JS booking widgets, WhatsApp and stack detection with Playwright ✅
4. `004-scoring-export`: ranked CSV with outreach drafts ✅
5. `005-dashboard`: local review UI with status, notes and draft editing ✅
6. `006-outreach`: one confirmed email per lead, with history, replies and a daily cap ✅
7. `007-contact-emails`: public contact emails with evidence, CLI listing and recipient prefill ✅
8. `008-suppression-list`: addresses and domains that are never emailed, from the dashboard and CLI ✅
9. `009-inbox-intake`: read-only mailbox check that suppresses bounces and opt-outs and shows replies ✅
10. `010-follow-up`: due list and one confirmed, threaded follow-up per quiet lead ✅
