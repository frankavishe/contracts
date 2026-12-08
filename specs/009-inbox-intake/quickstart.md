# Quickstart: Inbox Intake

## Tests
```powershell
uv run pytest
uv run ruff check
```
All pass offline. New tests: `tests/test_inbox_classify.py`, `tests/test_inbox.py`,
`tests/test_web_inbox.py`, the `message_id` migration test, and additions to `tests/test_cli.py`.
Fixtures in `tests/fixtures/inbox/`: hard DSN (5.1.1), soft DSN (4.2.2), text-only bounce, a bounce
for an address never emailed, an opt-out under a quoted line, a reply whose only "no thanks" is
quoted, a colleague's opt-out reply (threaded), an ordinary reply, an auto-reply, a newsletter, and
a message with no Message-ID.

## Settings (`.env`, never committed)
```
IMAP_HOST=imap.example.com
IMAP_PORT=993
IMAP_SECURITY=ssl
IMAP_USER=me@example.com
IMAP_PASSWORD=...
IMAP_FOLDER=INBOX
```

## Manual check (reads the mailbox only; sends nothing)
```powershell
uv run friction inbox check --limit 20      # prints the summary; exit 0
uv run friction inbox check --limit 20      # second run: everything "already processed"
uv run friction inbox list
uv run friction suppress list               # bounce / opt_out entries with their lead
uv run friction runs                        # an `inbox` run per check
uv run friction dashboard                   # /inbox: Check inbox button and summary;
                                            # lead page: Inbox section, "Reply received" notice
```
Expected: the mailbox's messages keep their read/unread state. Lead statuses are the same before
and after. A wrong `IMAP_PASSWORD` gives `Inbox check failed: …` without the password and exits
2. See [contracts/cli.md](./contracts/cli.md) and [contracts/http.md](./contracts/http.md).
