# CLI Contract: `friction` (Phase 5 additions)

## `friction dashboard [--host HOST] [--port PORT]`
- Serves the review dashboard (contracts/http.md) until Ctrl+C. `--host` defaults to `127.0.0.1`,
  `--port` to `8000` (1–65535).
- Prints `Dashboard on http://<host>:<port> (Ctrl+C to stop). Nothing is sent from here.` first.
- A host other than `127.0.0.1`/`localhost` also prints a warning that the dashboard has no login.
- It makes no outbound requests.

## `friction export` (changed)
- The CSV gains `status` and `note` columns, uses edited drafts and leaves out `rejected` leads
  (data-model.md). Options, messages and exit codes are unchanged.

## `friction scores` (unchanged)
- Same ordering. Review status is not shown here; use the dashboard.
