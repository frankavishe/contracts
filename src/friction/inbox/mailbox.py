"""Read-only mailbox access behind a tiny protocol, so tests never open a socket (research R2).

`ImapMailbox` selects the folder read-only and fetches with `BODY.PEEK[]`: no flag (Seen or
any other) is changed, and nothing is moved, deleted or sent.
"""

import imaplib
import ssl
from collections.abc import Callable, Iterator
from datetime import date
from typing import Protocol

from friction.config import Settings

TIMEOUT = 30.0
MAX_ERROR = 500


class Mailbox(Protocol):
    def messages(self, since: date, limit: int) -> Iterator[bytes]: ...


class MailboxError(Exception):
    """The mailbox could not be read (connection, TLS, login, folder). Text is scrubbed."""


def imap_problems(settings: Settings) -> list[str]:
    """Names of missing IMAP settings; empty means the inbox is configured. Never values."""
    password = settings.imap_password.get_secret_value() if settings.imap_password else ""
    return [name for name, value in (("IMAP_HOST", settings.imap_host),
                                     ("IMAP_USER", settings.imap_user),
                                     ("IMAP_PASSWORD", password))
            if not (value or "").strip()]


def scrub_imap(text: str, settings: Settings) -> str:
    """Remove the IMAP password from any text that is stored or shown."""
    if settings.imap_password is not None:
        secret = settings.imap_password.get_secret_value()
        if secret:
            text = text.replace(secret, "***")
    return text[:MAX_ERROR]


def _check(result, what: str) -> list:
    typ, data = result
    if typ != "OK":
        raise imaplib.IMAP4.error(f"{what} failed: {data!r}")
    return data


class ImapMailbox:
    """Reads the user's own mailbox over TLS. Certificates are verified."""

    def __init__(self, settings: Settings, imap_factory: Callable | None = None):
        self.settings = settings
        self.imap_factory = imap_factory

    def _connect(self):
        s = self.settings
        context = ssl.create_default_context()
        if self.imap_factory is not None:
            return self.imap_factory(s, context)
        if s.imap_security == "ssl":
            return imaplib.IMAP4_SSL(s.imap_host, s.imap_port, ssl_context=context,
                                     timeout=TIMEOUT)
        imap = imaplib.IMAP4(s.imap_host, s.imap_port, timeout=TIMEOUT)
        try:
            imap.starttls(ssl_context=context)
        except BaseException:
            imap.shutdown()
            raise
        return imap

    def messages(self, since: date, limit: int) -> Iterator[bytes]:
        s = self.settings
        try:
            imap = self._connect()
        except (imaplib.IMAP4.error, OSError, ssl.SSLError) as exc:
            raise MailboxError(scrub_imap(f"{type(exc).__name__}: {exc}", s)) from None
        try:
            _check(imap.login(s.imap_user, s.imap_password.get_secret_value()), "LOGIN")
            _check(imap.select(s.imap_folder, readonly=True), "SELECT")
            data = _check(imap.uid("SEARCH", None, "SINCE", since.strftime("%d-%b-%Y")),
                          "SEARCH")
            uids = sorted(int(u) for u in b" ".join(d or b"" for d in data).split())[:limit]
            for uid in uids:
                fetched = _check(imap.uid("FETCH", str(uid), "(BODY.PEEK[])"), "FETCH")
                raw = next((part[1] for part in fetched
                            if isinstance(part, tuple) and len(part) > 1), None)
                if raw:
                    yield raw
        except (imaplib.IMAP4.error, OSError, ssl.SSLError) as exc:
            raise MailboxError(scrub_imap(f"{type(exc).__name__}: {exc}", s)) from None
        finally:
            try:
                imap.logout()
            except (imaplib.IMAP4.error, OSError, ssl.SSLError):
                pass
