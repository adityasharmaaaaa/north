"""Delivery channels behind Protocols, so tests swap in fakes and nothing leaves the machine.

`WebPush` signs with the VAPID keys from `make vapid` (pywebpush; sync, so it runs in a
thread). `Smtp` sends plain-text + HTML email over STARTTLS with the stdlib. Either is off
when not configured, and the settings page says so."""

import asyncio
import json
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any, Literal, Protocol

import structlog

from app.core.config import get_settings

log = structlog.get_logger()

PushResult = Literal["ok", "gone", "error"]


@dataclass(frozen=True)
class PushTarget:
    endpoint: str
    p256dh: str
    auth: str


class PushSender(Protocol):
    def configured(self) -> bool: ...

    async def send(self, target: PushTarget, payload: dict[str, Any]) -> PushResult: ...


class Mailer(Protocol):
    def configured(self) -> bool: ...

    async def send(self, to: str, subject: str, text: str, html: str | None = None) -> None: ...


class WebPush:
    def configured(self) -> bool:
        s = get_settings()
        return bool(s.vapid_public_key and s.vapid_private_key)

    def _send(self, target: PushTarget, payload: dict[str, Any]) -> PushResult:
        from pywebpush import WebPushException, webpush

        s = get_settings()
        assert s.vapid_private_key is not None
        try:
            webpush(
                subscription_info={
                    "endpoint": target.endpoint,
                    "keys": {"p256dh": target.p256dh, "auth": target.auth},
                },
                data=json.dumps(payload),
                vapid_private_key=s.vapid_private_key.get_secret_value(),
                vapid_claims={"sub": s.vapid_subject},
                timeout=10,
                ttl=60 * 60 * 12,
            )
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):
                return "gone"
            log.warning("push.failed", status=status, error=str(exc)[:200])
            return "error"
        except Exception as exc:  # network trouble: retried next run
            log.warning("push.failed", error=str(exc)[:200])
            return "error"
        return "ok"

    async def send(self, target: PushTarget, payload: dict[str, Any]) -> PushResult:
        return await asyncio.to_thread(self._send, target, payload)


class Smtp:
    def configured(self) -> bool:
        s = get_settings()
        return bool(s.smtp_host and (s.smtp_from or s.smtp_user))

    def _send(self, to: str, subject: str, text: str, html: str | None) -> None:
        s = get_settings()
        assert s.smtp_host is not None
        msg = EmailMessage()
        msg["From"] = s.smtp_from or s.smtp_user or ""
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(text)
        if html:
            msg.add_alternative(html, subtype="html")
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            if s.smtp_starttls:
                smtp.starttls()
            if s.smtp_user and s.smtp_password:
                smtp.login(s.smtp_user, s.smtp_password.get_secret_value())
            smtp.send_message(msg)

    async def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        await asyncio.to_thread(self._send, to, subject, text, html)


_push: PushSender | None = None
_mailer: Mailer | None = None


def set_push_sender(sender: PushSender | None) -> None:
    global _push
    _push = sender


def set_mailer(mailer: Mailer | None) -> None:
    global _mailer
    _mailer = mailer


def push_sender() -> PushSender:
    return _push or WebPush()


def mailer() -> Mailer:
    return _mailer or Smtp()
