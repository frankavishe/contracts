# CLI Contract: Phase 10 additions

## `friction follow-ups [--limit N]`
Prints the due leads, oldest send first, in a table: `id`, `name`, `to`, `last sent` (UTC
date), `days`, `follow-ups` (`n/max`). Default limit 100.
- No due leads: `No leads are due for a follow-up.` (exit 0)
- Follow-ups off: `Follow-ups are turned off (FRICTION_MAX_FOLLOW_UPS=0).` (exit 0)

## `friction follow-up --company ID [--subject S] [--yes]`
Builds the follow-up with the same checks as the dashboard and prints:

```
From:    Me <me@example.com>
To:      owner@spa.co.tz
Subject: Re: A quick note about Spa
In-Reply-To: <sent-1@example.com>      (only when known)

<full body>
```

then asks `Send this follow-up?` (default no) unless `--yes`.
- Answer no: `Not sent.` (exit 0); nothing stored.
- Refused (not due, SMTP missing, bad subject, cap…): `Not sent: <reason>` on stderr, exit 2.
- Mail server failure: `Sending failed: <scrubbed error>` on stderr, exit 1; the attempt is
  stored as failed.
- Sent: `Follow-up sent to <addr> (run #N).` exit 0.
