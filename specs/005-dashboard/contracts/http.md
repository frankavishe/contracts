# HTTP Contract: local dashboard

All pages are HTML rendered on the server and autoescaped. Every POST goes through the Origin guard
(research R5): a cross-origin `Origin`/`Referer` gives 403 and changes nothing.

## `GET /`
- Query: `min_score` (int ≥ 1, default 1), `code` (str, optional), `status` (one of the four, optional),
  `limit` (int ≥ 1, default 100).
- Shows: rank, id, name (a link to `/leads/{id}`), category, score, codes, status, review count.
  The filter form keeps its values. A link to `/export.csv` carries the current `min_score`.
- No leads: "No scored leads" with a hint to run the audits and press Re-score.
- Invalid query values: 422.

## `GET /leads/{company_id}`
- Shows: the company details, score and codes (or "not scored"), "closed" when
  `CLOSED_PERMANENTLY`, a signals table (code, severity, detected time, every evidence key: value),
  the latest DOM audit (platform/stack, booking provider, WhatsApp, `<img src="/screenshots/{id}">`
  or "No screenshot"), the review form (status select + note), the draft form (textarea with the
  effective draft) and, when the draft was edited, the generated draft read-only.
- Unknown id: 404 page.

## `POST /leads/{company_id}/review`
- Form: `status` (required, one of the four), `note` (optional, ≤ 10,000).
- 303 → `/leads/{company_id}`. An invalid status or an over-long note: 400. Unknown id: 404.

## `POST /leads/{company_id}/draft`
- Form: `draft` (optional, ≤ 10,000). Blank resets to the generated draft.
- 303 → `/leads/{company_id}`. Over-long text: 400. Unknown id: 404.

## `POST /score`
- Runs `run_scoring` (a `score` run). 303 → `/`.

## `GET /export.csv`
- Query: `min_score` (default 1), `limit` (default 50).
- Re-scores, then returns `text/csv; charset=utf-8` with
  `Content-Disposition: attachment; filename="leads-<UTC %Y%m%d>.csv"`. The body is UTF-8 with a BOM
  and uses the columns in data-model.md. Records an `export` run (`query="download"`).

## `GET /screenshots/{company_id}`
- Serves the latest stored screenshot if it is a file inside `FRICTION_SCREENSHOT_DIR`; otherwise
  404.
