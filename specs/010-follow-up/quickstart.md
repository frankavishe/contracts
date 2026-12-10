# Quickstart: Follow-up

## Tests
```powershell
uv run pytest
uv run ruff check
```
All pass offline. New tests: `tests/test_follow_up.py`, `tests/test_web_follow_up.py`, plus
additions to `tests/test_drafts.py`, `tests/test_db.py`, `tests/test_cli.py` and
`tests/test_inbox.py`.

## Settings (`.env`)
```
FRICTION_FOLLOW_UP_DAYS=5     # days after the last email before a lead is due
FRICTION_MAX_FOLLOW_UPS=1     # follow-ups per conversation; 0 turns follow-ups off
```
Sending also needs the phase 6 `SMTP_*` settings.

## Manual check
```powershell
uv run friction inbox check            # record replies first, so answered leads drop out
uv run friction follow-ups             # due leads
uv run friction follow-up --company 12 # shows the message; answer "n" to send nothing
uv run friction dashboard              # Follow-ups page; lead page → Follow-up section
```
After a confirmed follow-up, the lead stays "contacted", the history shows a `follow-up` row,
`friction runs` shows a `follow_up` run, and the lead leaves the due list.
