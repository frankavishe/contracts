"""Parse one raw mailbox message and say what it is (research R3–R6). Pure: no DB, no network.

Order of checks: bounce (delivery-status report, then the text fallback) → auto-reply →
opt-out (the reply's own words only) → reply.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email import message_from_bytes, policy
from email.message import Message
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser

KINDS = ("bounce", "soft_bounce", "opt_out", "auto_reply", "reply")
# A mailer-daemon message that names no permanent failure (a "delayed" notice in plain text).
# It is never matched to a lead, so it is stored as unmatched (R3).
DELIVERY_NOTICE = "delivery_notice"
MAX_SUBJECT = 200
MAX_EXCERPT = 500
TEXT_BOUNCE_STATUS = "5.0.0"

_ID = re.compile(r"<[^<>\s]+>")
_ADDRESS = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}")
_STATUS = re.compile(r"\b[245]\.\d{1,3}\.\d{1,3}\b")
_HEADER_ID = re.compile(r"^Message-ID:\s*(<[^<>\s]+>)", re.IGNORECASE | re.MULTILINE)
_WROTE = re.compile(r"^\s*On\b.*\bwrote:\s*$", re.IGNORECASE)
_ORIGINAL = re.compile(r"^\s*-{2,}\s*Original Message\s*-{2,}\s*$", re.IGNORECASE)
_FROM = re.compile(r"^\s*From:\s", re.IGNORECASE)
_SENT_OR_DATE = re.compile(r"^\s*(Sent|Date):\s", re.IGNORECASE)
_OPT_OUT = re.compile(r"\b(?:no\s+thanks|no\s+thank\s+you|unsubscribe|remove\s+me|"
                      r"not\s+interested|do\s+not\s+contact|don['\u2019]t\s+contact)\b",
                      re.IGNORECASE)
_BOUNCE_SENDERS = ("mailer-daemon", "postmaster")
_BOUNCE_SUBJECTS = ("undeliverable", "delivery status notification", "mail delivery failed")
_PERMANENT = ("user unknown", "does not exist", "no such user", "address rejected",
              "recipient address rejected", "mailbox unavailable")
_AUTO_SUBJECTS = ("out of office", "automatic reply", "auto:", "autoreply")


@dataclass(frozen=True)
class Parsed:
    key: str
    sender: str | None
    subject: str | None
    received_at: datetime | None  # aware, UTC
    references: tuple[str, ...]
    own_text: str
    excerpt: str
    kind: str = "reply"
    failed: tuple[tuple[str, str], ...] = ()  # (address, status) of failed recipients


# --- headers -----------------------------------------------------------------------------------

def _header(msg: Message, name: str) -> str:
    try:
        value = msg.get(name)
    except Exception:  # noqa: BLE001  (a malformed header must not stop the run)
        return ""
    return str(value) if value is not None else ""


def _has(msg: Message, name: str) -> bool:
    try:
        return name in msg
    except Exception:  # noqa: BLE001
        return False


def message_key(msg: Message) -> str:
    """The Message-ID (angle brackets kept, whitespace removed), or a fingerprint (R6)."""
    mid = "".join(_header(msg, "Message-ID").split())
    if mid:
        return mid
    base = "\x00".join(_header(msg, h) for h in ("From", "Date", "Subject"))
    return "sha256:" + hashlib.sha256(base.encode("utf-8", "replace")).hexdigest()


def _received_at(msg: Message) -> datetime | None:
    value = _header(msg, "Date").strip()
    if not value:
        return None
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if when is None:
        return None
    if when.utcoffset() is None:  # "-0000": UTC with no stated zone
        return when.replace(tzinfo=UTC)
    return when.astimezone(UTC)


def _sender(msg: Message) -> str | None:
    address = parseaddr(_header(msg, "From"))[1].strip().lower()
    return address or None


# --- text --------------------------------------------------------------------------------------

class _HtmlText(HTMLParser):
    """Visible text of an HTML part, without quoted (<blockquote>) text, scripts or styles."""

    BLOCKS = frozenset({"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
                        "table", "hr"})
    SKIP = frozenset({"blockquote", "script", "style", "head"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)


def _part_text(part: Message) -> str:
    try:
        content = part.get_content()
    except (LookupError, ValueError, AssertionError, AttributeError):
        payload = part.get_payload(decode=True) or b""
        content = payload.decode("utf-8", "replace")
    if isinstance(content, bytes):
        content = content.decode("utf-8", "replace")
    return content if isinstance(content, str) else ""


def _first_text(msg: Message) -> str:
    """The first inline text/plain part, else the first text/html part with tags removed."""
    html = None
    for part in msg.walk():
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        ctype = part.get_content_type()
        if ctype == "text/plain":
            return _part_text(part).replace("\r\n", "\n").replace("\r", "\n")
        if ctype == "text/html" and html is None:
            html = part
    if html is None:
        return ""
    parser = _HtmlText()
    parser.feed(_part_text(html))
    parser.close()
    text = "".join(parser.parts).replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.strip() for line in text.split("\n"))


def _cut(text: str) -> str:
    """The text above the first quote or signature marker (R5)."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if (line.lstrip().startswith(">")
                or _WROTE.match(line)
                or (line.lstrip().lower().startswith("on ")
                    and _WROTE.match(line.rstrip() + " " + nxt.strip()))
                or _ORIGINAL.match(line)
                or (_FROM.match(line)
                    and any(_SENT_OR_DATE.match(x) for x in lines[i + 1:i + 5]))
                or line.rstrip() == "--"):
            return "\n".join(lines[:i]).strip()
    return text.strip()


def own_text(msg: Message) -> str:
    """The reply's own words: the first text part cut at quotes and the signature (R5)."""
    return _cut(_first_text(msg))


def _collapse(text: str, limit: int = MAX_EXCERPT) -> str:
    return " ".join(text.split())[:limit]


# --- bounces (R3) ------------------------------------------------------------------------------

def _field(block, name: str) -> str:
    return _header(block, name).strip() if isinstance(block, Message) else ""


def _dsn_blocks(part: Message) -> list[Message]:
    payload = part.get_payload()
    if isinstance(payload, list):
        return [b for b in payload if isinstance(b, Message)]
    text = payload if isinstance(payload, str) else ""
    blocks = []
    for chunk in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        if chunk.strip():
            blocks.append(message_from_bytes(chunk.strip().encode() + b"\n",
                                             policy=policy.default))
    return blocks


def _dsn(msg: Message) -> tuple[list[tuple[str, str, bool]], str] | None:
    """(recipient, status, hard) for each failed or delayed recipient, plus an excerpt."""
    if (msg.get_content_type() != "multipart/report"
            or str(msg.get_param("report-type", "")).lower() != "delivery-status"):
        return None
    recipients: list[tuple[str, str, bool]] = []
    excerpt = ""
    for part in msg.walk():
        if part.get_content_type() != "message/delivery-status":
            continue
        for block in _dsn_blocks(part):
            raw = _field(block, "Final-Recipient") or _field(block, "Original-Recipient")
            if not raw:
                continue
            address = raw.split(";", 1)[-1].strip().strip("<>").lower()
            action = _field(block, "Action").lower()
            found = _STATUS.search(_field(block, "Status"))
            status = found.group(0) if found else ""
            if status.startswith("5") or action == "failed":
                hard = True
                status = status or TEXT_BOUNCE_STATUS
            elif status.startswith("4") or action == "delayed":
                hard = False
                status = status or "4.0.0"
            else:
                continue
            recipients.append((address, status, hard))
            if not excerpt:
                diagnostic = _field(block, "Diagnostic-Code")
                excerpt = f"{address}: {diagnostic or (action + ' ' + status).strip()}"
    return recipients, excerpt


def _looks_like_bounce(sender: str | None, subject: str) -> bool:
    local = (sender or "").partition("@")[0]
    return local in _BOUNCE_SENDERS or subject.lower().startswith(_BOUNCE_SUBJECTS)


def _text_bounce(text: str) -> tuple[list[str], str] | None:
    """Addresses and the failure line when the text names a permanent failure."""
    lower = text.lower()
    if not any(p in lower for p in _PERMANENT):
        return None
    addresses = list(dict.fromkeys(a.lower() for a in _ADDRESS.findall(text)))
    if not addresses:
        return None
    line = next((ln for ln in text.split("\n") if any(p in ln.lower() for p in _PERMANENT)),
                "")
    return addresses, _collapse(line)


def _original_ids(msg: Message) -> list[str]:
    """Message-IDs of an attached original (message/rfc822 or text/rfc822-headers)."""
    ids = []
    for part in msg.walk():
        ctype = part.get_content_type()
        if ctype == "message/rfc822":
            payload = part.get_payload()
            inner = payload[0] if isinstance(payload, list) and payload else payload
            if isinstance(inner, Message):
                ids += _ID.findall(_header(inner, "Message-ID"))
        elif ctype == "text/rfc822-headers":
            ids += _HEADER_ID.findall(_part_text(part))
    return ids


# --- auto-replies (R4) and opt-outs (R5) -------------------------------------------------------

def is_auto_reply(msg: Message, subject: str) -> bool:
    auto = _header(msg, "Auto-Submitted").strip().lower()
    return ((bool(auto) and auto != "no")
            or _has(msg, "X-Autoreply") or _has(msg, "X-Autorespond")
            or _header(msg, "Precedence").strip().lower() == "auto_reply"
            or subject.lower().startswith(_AUTO_SUBJECTS))


def is_opt_out(text: str) -> bool:
    if _OPT_OUT.search(text):
        return True
    first = next((ln for ln in text.split("\n") if ln.strip()), "")
    return re.sub(r"[^\w\s]", "", first).strip().lower() == "stop"


# --- the parse -------------------------------------------------------------------------------

def parse(raw: bytes) -> Parsed:
    msg = message_from_bytes(raw, policy=policy.default)
    sender = _sender(msg)
    subject_full = " ".join(_header(msg, "Subject").split())
    subject = subject_full[:MAX_SUBJECT] or None
    references = _ID.findall(_header(msg, "In-Reply-To")) + _ID.findall(_header(msg, "References"))
    text = own_text(msg)
    base = {"key": message_key(msg), "sender": sender, "subject": subject,
            "received_at": _received_at(msg), "own_text": text}

    dsn = _dsn(msg)
    if dsn is not None and dsn[0]:
        recipients, excerpt = dsn
        hard = tuple((a, s) for a, s, h in recipients if h)
        soft = tuple((a, s) for a, s, h in recipients if not h)
        refs = tuple(dict.fromkeys(references + _original_ids(msg)))
        return Parsed(**base, references=refs, excerpt=_collapse(excerpt),
                      kind="bounce" if hard else "soft_bounce", failed=hard or soft)
    if _looks_like_bounce(sender, subject_full):
        refs = tuple(dict.fromkeys(references + _original_ids(msg)))
        found = _text_bounce(_first_text(msg))
        if found is None:
            return Parsed(**base, references=refs, excerpt=_collapse(text),
                          kind=DELIVERY_NOTICE)
        addresses, line = found
        return Parsed(**base, references=refs, excerpt=line, kind="bounce",
                      failed=tuple((a, TEXT_BOUNCE_STATUS) for a in addresses))

    refs = tuple(dict.fromkeys(references))
    if is_auto_reply(msg, subject_full):
        kind = "auto_reply"
    elif is_opt_out(text):
        kind = "opt_out"
    else:
        kind = "reply"
    return Parsed(**base, references=refs, excerpt=_collapse(text), kind=kind)
