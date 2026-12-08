# HTTP Contract: dashboard (Phase 7 changes)

## `GET /leads/{id}` (changed)
- New "Contact emails" section after "Business":
  - When rows exist: a table in rank order with address, method (`mailto` / `text`) and the source
    page. The source is a link (`rel="noreferrer noopener"`, `target="_blank"`) only when it is an
    http(s) URL.
  - Otherwise: `None found on the website. Run an audit to look again.`
- The send form's `to` field value: last recipient for the lead, else the best found email, else
  empty.

No new routes. No new outbound requests from the dashboard.
