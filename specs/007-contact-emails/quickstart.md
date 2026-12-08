# Quickstart: Contact Email Extraction

## Tests
```powershell
uv run pytest
```
All pass offline. The new tests cover extraction (`tests/test_emails.py`), audit wiring
(`tests/test_audit_emails.py`), the dashboard section and prefill, and the CLI.

## Manual check (live, small)
```powershell
uv run friction audit --company <ID> --force --no-pagespeed   # summary shows emails=<n>
uv run friction emails --company <ID>                         # addresses with method and source
uv run friction dashboard                                     # lead page: "Contact emails" section,
                                                              # recipient prefilled
uv run friction send --company <ID>                           # answer N: shows the found address
```
Expected: each address listed appears on its source page. Scores (`friction scores`) are the same
before and after the audit, apart from signal changes on the site itself.
See [contracts/cli.md](./contracts/cli.md) and [contracts/http.md](./contracts/http.md).
