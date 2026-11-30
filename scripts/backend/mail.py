"""Mail transports and an idempotent delivery state machine.

States: pending -> sending -> sent | failed | ambiguous. The rendered message is stored before the
first attempt, so a retry sends byte-identical content with the same Idempotency-Key. Resend keeps
keys for 24 hours (https://resend.com/docs/dashboard/emails/idempotency-keys). An outcome that is
unknown after that window stays 'ambiguous' and is never re-sent automatically.
"""

import json
import os
import re
import socket
from dataclasses import dataclass, field
from datetime import timedelta
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

RESEND = "https://api.resend.com/emails"
KEY_WINDOW = timedelta(hours=23)
MAX_ATTEMPTS = 4
ADDRESS = re.compile(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+")


@dataclass(frozen=True)
class Message:
    key: str
    sender: str
    recipient: str
    subject: str
    html: str
    text: str
    tags: tuple = ()


@dataclass(frozen=True)
class Delivery:
    status: str  # sent | failed | ambiguous | retry
    provider_id: str | None = None
    error: str | None = None


@dataclass
class MemoryTransport:
    """Test adapter. Simulates Resend idempotency: a repeated key returns the first id."""

    fail: list = field(default_factory=list)
    sent: list = field(default_factory=list)
    keys: dict = field(default_factory=dict)

    def send(self, message: Message) -> Delivery:
        if self.fail:
            outcome = self.fail.pop(0)
            if outcome == "timeout_after_send":
                self.keys.setdefault(message.key, f"mem-{len(self.keys) + 1}")
                self.sent.append(message)
                return Delivery("ambiguous", error="timeout")
            return Delivery(outcome, error="simulated " + outcome)
        if message.key in self.keys:
            return Delivery("sent", self.keys[message.key])
        self.keys[message.key] = f"mem-{len(self.keys) + 1}"
        self.sent.append(message)
        return Delivery("sent", self.keys[message.key])


class ResendTransport:
    def __init__(self, api_key, opener=None, timeout=20):
        if not api_key or not api_key.startswith("re_"):
            raise ValueError("RESEND_API_KEY is missing or malformed")
        self._key = api_key
        self.opener = opener or build_opener()
        self.timeout = timeout

    def send(self, message: Message) -> Delivery:
        body = {
            "from": message.sender,
            "to": [message.recipient],
            "subject": message.subject,
            "html": message.html,
            "text": message.text,
            "tags": [{"name": k, "value": v} for k, v in message.tags],
        }
        request = Request(
            RESEND,
            data=json.dumps(body, ensure_ascii=False).encode(),
            method="POST",
            headers={
                "Authorization": "Bearer " + self._key,
                "Content-Type": "application/json",
                "User-Agent": "EU-Legislative-Monitor/0.4",
                "Idempotency-Key": message.key,
            },
        )
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                data = json.loads(response.read(65_536) or b"{}")
                if response.status == 200 and isinstance(data.get("id"), str):
                    return Delivery("sent", data["id"])
                return Delivery("ambiguous", error=f"Unexpected HTTP {response.status}")
        except HTTPError as error:
            try:
                detail = json.loads(error.read(4096) or b"{}")
            except ValueError:
                detail = {}
            finally:
                error.close()
            name = str(detail.get("name") or "")
            text = f"HTTP {error.code} {name}".strip()
            if error.code == 409 and name == "concurrent_idempotent_requests":
                return Delivery("ambiguous", error=text)
            if error.code == 429 and name == "rate_limit_exceeded":
                return Delivery("retry", error=text)
            if error.code >= 500:
                return Delivery("ambiguous", error=text)
            return Delivery("failed", error=text)
        except (TimeoutError, socket.timeout, URLError, HTTPException, OSError, ValueError) as error:
            # The request may have reached Resend. Only the idempotency key makes a retry safe.
            return Delivery("ambiguous", error=type(error).__name__)


@dataclass(frozen=True)
class MailSettings:
    mode: str  # off | dry-run | send
    sender: str | None
    app_url: str
    alert_recipient: str | None
    api_key: str | None

    @classmethod
    def from_env(cls, requested=None, env=None):
        env = os.environ if env is None else env
        mode = requested or env.get("MONITOR_MAIL_MODE") or "dry-run"
        if mode not in ("off", "dry-run", "send"):
            raise ValueError("MONITOR_MAIL_MODE must be off, dry-run or send")
        enabled = env.get("MONITOR_PRODUCTION_EMAILS") == "enabled"
        if mode == "send" and not enabled:
            # Production delivery needs a second, explicit switch. Default to a harmless dry run.
            mode = "dry-run"
        app = (env.get("APP_BASE_URL") or "http://localhost:3000").rstrip("/")
        if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:[0-9]+)?|http://(localhost|127\.0\.0\.1)(:[0-9]+)?", app):
            raise ValueError("APP_BASE_URL must be an https origin or a local http origin")
        sender = env.get("MAIL_FROM") or None
        if mode == "send" and (not sender or not ADDRESS.search(sender)):
            raise ValueError("MAIL_FROM is required to send mail")
        if mode == "send" and not (env.get("RESEND_API_KEY") or "").startswith("re_"):
            # Fail before collection, not after a publication has already committed.
            raise ValueError("RESEND_API_KEY is required to send mail")
        alert = env.get("MONITOR_ALERT_EMAIL") or None
        if alert and not ADDRESS.fullmatch(alert):
            raise ValueError("MONITOR_ALERT_EMAIL must be one address")
        return cls(mode, sender, app, alert, env.get("RESEND_API_KEY") or None)


def deliver(conn, transport, settings: MailSettings, limit=200):
    """Send pending and ambiguous messages. Never resend outside the idempotency window."""
    if settings.mode != "send":
        return {"mode": settings.mode, "sent": 0}
    rows = conn.execute(
        """SELECT notification_id,idempotency_key,recipient,subject,html,body_text,kind,status,attempts,created_at
           FROM monitor.notification
           WHERE status IN ('pending','sending','ambiguous') AND attempts<%s
             AND created_at>now()-%s::interval
           ORDER BY notification_id LIMIT %s""",
        (MAX_ATTEMPTS, f"{int(KEY_WINDOW.total_seconds())} seconds", limit),
    ).fetchall()
    result = {"mode": "send", "sent": 0, "failed": 0, "ambiguous": 0, "retry": 0}
    for nid, key, recipient, subject, html, text, kind, _, _, _ in rows:
        with conn.transaction():
            claimed = conn.execute(
                """UPDATE monitor.notification SET status='sending',attempts=attempts+1,last_attempt=now()
                   WHERE notification_id=%s AND status IN ('pending','sending','ambiguous') RETURNING 1""",
                (nid,),
            ).fetchone()
        if not claimed:
            continue
        outcome = transport.send(
            Message(key, settings.sender, recipient, subject, html, text, (("category", kind),))
        )
        status = {"sent": "sent", "failed": "failed", "retry": "pending"}.get(outcome.status, "ambiguous")
        conn.execute(
            """UPDATE monitor.notification SET status=%s,provider_id=coalesce(%s,provider_id),last_error=%s,
               sent_at=CASE WHEN %s='sent' THEN now() ELSE sent_at END WHERE notification_id=%s""",
            (status, outcome.provider_id, (outcome.error or None) and outcome.error[:1000], status, nid),
        )
        result[outcome.status if outcome.status in result else "ambiguous"] += 1
    stuck = conn.execute(
        """SELECT count(*) FROM monitor.notification WHERE status IN ('ambiguous','sending')
           AND (attempts>=%s OR created_at<=now()-%s::interval)""",
        (MAX_ATTEMPTS, f"{int(KEY_WINDOW.total_seconds())} seconds"),
    ).fetchone()[0]
    result["unresolved"] = stuck
    return result
