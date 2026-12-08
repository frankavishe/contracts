# Quickstart: Suppression List

## Tests
```powershell
uv run pytest
uv run ruff check
```
All pass offline. New tests: `tests/test_suppression.py`, `tests/test_web_suppress.py`, and
additions to `tests/test_outreach.py` and `tests/test_cli.py`.

## Manual check (no mail is sent)
```powershell
uv run friction suppress add info@clinic.co.tz --reason opt_out --note "asked by reply" --company <ID>
uv run friction suppress add spa.co.tz          # prints the domain warning
uv run friction suppress add gmail.com          # warns that it is a shared mail service
uv run friction suppress add https://www.spa.co.tz/   # refused, exit 2
uv run friction suppress list
uv run friction emails --company <ID>           # suppressed column filled for info@clinic.co.tz
uv run friction send --company <ID> --to hello@mail.spa.co.tz   # Not sent: … suppression list …
uv run friction suppress remove gmail.com
uv run friction dashboard                       # lead page: flags and Suppress forms;
                                                # /suppressions: list, add, remove
```
Expected: no command above sends anything; statuses (`friction scores`, the dashboard) are the same
before and after. See [contracts/cli.md](./contracts/cli.md) and
[contracts/http.md](./contracts/http.md).
