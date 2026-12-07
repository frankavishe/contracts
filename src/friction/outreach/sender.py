"""Mail submission behind a tiny protocol, so tests never open a socket (research R1, R2)."""

import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol

from friction.config import Settings

TIMEOUT = 30.0
MAX_ERROR = 500


class Sender(Protocol):
    def send(self, msg: EmailMessage) -> None: ...


def smtp_problems(settings: Settings) -> list[str]:
    """Names of missing or conflicting SMTP settings; empty means sending is configured.

    Only variable names are returned, never values.
    """
    problems = [name for name, value in (("SMTP_HOST", settings.smtp_host),
                                         ("SMTP_FROM", settings.smtp_from),
                                         ("SMTP_FROM_NAME", settings.smtp_from_name))
                if not (value or "").strip()]
    if settings.smtp_user:
        if settings.smtp_password is None or not settings.smtp_password.get_secret_value():
            problems.append("SMTP_PASSWORD")
        if settings.smtp_security == "none":
            problems.append("SMTP_SECURITY=none with SMTP_USER (password would be sent "
                            "unencrypted)")
    return problems


def scrub(text: str, settings: Settings) -> str:
    """Remove the password from any text that is stored or shown (SC-005)."""
    if settings.smtp_password is not None:
        secret = settings.smtp_password.get_secret_value()
        if secret:
            text = text.replace(secret, "***")
    return text[:MAX_ERROR]


class SmtpSender:
    """Sends through the user's own mail server. TLS certificates are verified."""

    def __init__(self, settings: Settings):
        self.settings = settings

    def send(self, msg: EmailMessage) -> None:
        s = self.settings
        if s.smtp_security == "ssl":
            smtp = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=TIMEOUT,
                                    context=ssl.create_default_context())
        else:
            smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=TIMEOUT)
        try:
            if s.smtp_security == "starttls":
                smtp.starttls(context=ssl.create_default_context())
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password.get_secret_value())
            smtp.send_message(msg)
        finally:
            try:
                smtp.quit()
            except (smtplib.SMTPException, OSError):
                smtp.close()
