"""ImapMailbox against a fake imaplib object: read-only, PEEK, oldest first (research R2)."""

import imaplib
from datetime import date

import pytest

from friction.inbox.mailbox import ImapMailbox, MailboxError, imap_problems, scrub_imap

from .fakes import imap_settings


class FakeImap:
    def __init__(self, search=b"5 1 3 2", login_error=None, fetch_error=None):
        self.search = search
        self.login_error = login_error
        self.fetch_error = fetch_error
        self.calls: list[tuple] = []

    def login(self, user, password):
        self.calls.append(("login", user))
        if self.login_error:
            raise imaplib.IMAP4.error(f"AUTHENTICATIONFAILED for {user} / {password}")
        return "OK", [b"logged in"]

    def select(self, folder, readonly=False):
        self.calls.append(("select", folder, readonly))
        return "OK", [b"5"]

    def uid(self, command, *args):
        self.calls.append(("uid", command) + args)
        if command == "SEARCH":
            return "OK", [self.search]
        if self.fetch_error:
            raise OSError("connection reset")
        return "OK", [(f"{args[0]} (UID {args[0]} BODY[] {{5}}".encode(),
                       f"raw-{args[0]}".encode()), b")"]

    def logout(self):
        self.calls.append(("logout",))
        return "BYE", [b""]


def mailbox(fake, **overrides):
    return ImapMailbox(imap_settings(**overrides), imap_factory=lambda settings, ctx: fake)


def test_reads_oldest_uids_read_only_with_peek():
    fake = FakeImap()
    got = list(mailbox(fake).messages(date(2026, 12, 7), 3))
    assert got == [b"raw-1", b"raw-2", b"raw-3"]
    assert ("select", "INBOX", True) in fake.calls
    assert ("uid", "SEARCH", None, "SINCE", "07-Dec-2026") in fake.calls
    fetches = [c for c in fake.calls if c[:2] == ("uid", "FETCH")]
    assert [c[2] for c in fetches] == ["1", "2", "3"]
    assert all(c[3] == "(BODY.PEEK[])" for c in fetches)
    assert fake.calls[-1] == ("logout",)


def test_folder_setting_used():
    fake = FakeImap(search=b"")
    assert list(mailbox(fake, IMAP_FOLDER="Replies").messages(date(2026, 1, 1), 10)) == []
    assert ("select", "Replies", True) in fake.calls


def test_login_error_is_scrubbed_and_logout_called():
    fake = FakeImap(login_error=True)
    with pytest.raises(MailboxError) as exc:
        list(mailbox(fake).messages(date(2026, 12, 7), 10))
    assert "s3cret-imap" not in str(exc.value) and "***" in str(exc.value)
    assert fake.calls[-1] == ("logout",)


def test_fetch_error_becomes_mailbox_error():
    fake = FakeImap(fetch_error=True)
    with pytest.raises(MailboxError, match="connection reset"):
        list(mailbox(fake).messages(date(2026, 12, 7), 10))
    assert fake.calls[-1] == ("logout",)


def test_connection_error_becomes_mailbox_error():
    def refuse(settings, ctx):
        raise ConnectionRefusedError("refused")
    box = ImapMailbox(imap_settings(), imap_factory=refuse)
    with pytest.raises(MailboxError, match="refused"):
        list(box.messages(date(2026, 12, 7), 10))


def test_imap_problems_lists_names_only():
    assert imap_problems(imap_settings()) == []
    assert imap_problems(imap_settings(IMAP_HOST="", IMAP_PASSWORD="")) == ["IMAP_HOST",
                                                                           "IMAP_PASSWORD"]
    names = imap_problems(imap_settings(IMAP_USER=" "))
    assert names == ["IMAP_USER"]


def test_scrub_imap_hides_password_and_cuts():
    text = scrub_imap("bad s3cret-imap " + "x" * 600, imap_settings())
    assert "s3cret-imap" not in text and text.startswith("bad ***") and len(text) == 500
