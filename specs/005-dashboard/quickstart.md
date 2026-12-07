# Quickstart: Lead Review Dashboard

## Prerequisites
- Phases 1–4 set up (`uv sync`). The database holds audited companies, and `friction score` has
  run at least once.

## Tests (offline)
```powershell
uv run pytest
```
Expected: all green. No network is used.

## Smoke run
```powershell
uv run friction dashboard            # Dashboard on http://127.0.0.1:8000 ...
```
1. Open http://127.0.0.1:8000. The order matches `uv run friction scores`.
2. Filter by a code (for example `slow_mobile`) and by status. The address bar keeps the filters.
3. Open a lead. Each signal lists its evidence. A lead with a DOM audit shows its screenshot.
4. Set the status to `to_contact` with a note, and save. The list shows the new status.
5. Edit the draft and save; clear it and save again. The generated draft comes back.
6. Reject one lead. Press "Download CSV". The file has `status` and `note` columns, your edited
   draft, and no rejected lead.
7. Press "Re-score". The statuses, notes and drafts are unchanged.
8. `uv run friction runs -n 3` shows the `score` and `export` (`download`) runs.
