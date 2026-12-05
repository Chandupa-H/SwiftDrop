import asyncio
import json
import logging
import os
import socket
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import settings
from app.db.session import get_session_factory
from app.modules.webhooks.models import WebhookConfiguration as Config, WebhookDeliveryLog as Log
from app.modules.webhooks.transport import callback_url, compute_hmac_signature, send_signed

logger = logging.getLogger(__name__)
EVENTS = tuple("order." + status for status in (
    "created", "picked_up", "in_transit", "out_for_delivery", "delivered", "failed", "cancelled"
))
RETRY_DELAYS = (5, 30, 120)


def secret_cipher():
    try:
        return Fernet(settings.WEBHOOK_ENCRYPTION_KEY or "")
    except ValueError as exc:
        raise HTTPException(503, "Configure WEBHOOK_ENCRYPTION_KEY on the backend.") from exc


def signing_secret(config):
    try:
        return secret_cipher().decrypt(config.encrypted_secret.encode()).decode()
    except InvalidToken as exc:
        raise HTTPException(503, "The configured key cannot read the webhook signing secret.") from exc


async def get_config(session, merchant_id):
    return await session.scalar(select(Config).where(Config.merchant_id == merchant_id))


async def save_config(session, merchant_id, changes):
    from app.modules.merchants.models import Merchant
    # Serialize concurrent first-time saves even before a configuration exists.
    await session.execute(select(Merchant.id).where(Merchant.id == merchant_id).with_for_update())
    config = await get_config(session, merchant_id)
    if config is None:
        config = Config(merchant_id=merchant_id, target_url="", is_active=False,
                        subscribed_events=list(EVENTS))
        signing_key = secrets.token_urlsafe(32)
        config.encrypted_secret = secret_cipher().encrypt(signing_key.encode()).decode()
        session.add(config)
    if changes.get("target_url") is not None:
        value = changes["target_url"].strip()
        try:
            callback_url(value)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        config.target_url = value
    if changes.get("subscribed_events") is not None:
        events = changes["subscribed_events"]
        if any(event not in (*EVENTS, "*") for event in events):
            raise HTTPException(422, "Unknown webhook event.")
        config.subscribed_events = list(dict.fromkeys(events))
    if changes.get("secret_key") is not None:
        key = changes["secret_key"].encode()
        if not 24 <= len(key) <= 96:
            raise HTTPException(422, "Use a signing secret between 24 and 96 bytes.")
        config.encrypted_secret = secret_cipher().encrypt(key).decode()
    if changes.get("is_active") is not None:
        config.is_active = changes["is_active"]
    if config.is_active and (not config.target_url or not config.subscribed_events):
        raise HTTPException(422, "An active webhook needs an endpoint and at least one event.")
    await session.flush()
    return config


def config_view(config):
    return dict(target_url=config.target_url if config else "",
                secret_key=signing_secret(config) if config else "",
                subscribed_events=config.subscribed_events if config else list(EVENTS),
                is_active=bool(config and config.is_active))


def subscribed(config, event):
    return config and config.is_active and (
        event in config.subscribed_events or "*" in config.subscribed_events
    )


def make_delivery(config, tracking, event, *, failure_reason=None, test=False):
    delivery_id = "wh-" + uuid.uuid4().hex
    data = {"tracking_number": tracking, "status": event.removeprefix("order.")}
    if event == "order.failed" and failure_reason:
        data["failure_reason"] = failure_reason
    payload = {"id": delivery_id, "event": event, "timestamp": datetime.now(timezone.utc).isoformat(),
               "data": data}
    if test:
        payload["test"] = True
    return Log(merchant_id=config.merchant_id, delivery_id=delivery_id, tracking_number=tracking,
               event_type=event, target_url=config.target_url, attempt_number=1,
               delivery_status="pending", status_text="Queued",
               payload_summary=json.dumps(payload, separators=(",", ":")))


async def queue_event(session, parcel, event, *, failure_reason=None):
    if getattr(parcel, "merchant_id", None) is None or event not in EVENTS:
        return
    config = await get_config(session, parcel.merchant_id)
    if subscribed(config, event):
        session.add(make_delivery(config, parcel.tracking_number, event, failure_reason=failure_reason))
        session.info.setdefault("webhook_queued", set()).add((parcel.merchant_id, parcel.tracking_number))


async def change_status(session, parcel, status, *, failed=False, failure_reason=None):
    if parcel.status == status:
        return
    parcel.status = status
    event = "order.failed" if failed else "order." + status.value
    await queue_event(session, parcel, event, failure_reason=failure_reason)


async def attempt(row, config):
    started = time.monotonic()
    try:
        secret = signing_secret(config)
        code = await asyncio.wait_for(send_signed(row.target_url, row.payload_summary.encode(),
                                      row.event_type, row.delivery_id, secret), timeout=8)
        row.status_code = code
        row.status_text = f"HTTP {code}"
        transient = code in (408, 425, 429) or code >= 500
        success = 200 <= code < 300
    except HTTPException as exc:
        logger.error("Webhook signing failed delivery=%s merchant=%s runtime=%s host=%s reason=%s",
                     row.delivery_id, row.merchant_id, "vercel" if os.getenv("VERCEL") else "worker",
                     socket.gethostname(), exc.detail)
        row.status_code = None
        row.status_text = "Signing secret unavailable"
        row.error_message = str(exc.detail)
        success, transient = False, True
    except (ValueError, OSError, httpx.HTTPError, asyncio.TimeoutError) as exc:
        row.status_code = None
        row.error_message = type(exc).__name__
        row.status_text = "Connection failed" if not isinstance(exc, ValueError) else "Invalid destination"
        success = False
        transient = not isinstance(exc, ValueError)
    row.duration_ms = round((time.monotonic() - started) * 1000)
    row.delivery_status = "delivered" if success else "failed"
    return transient


async def dispatch_one(session: AsyncSession, scope=None):
    now = datetime.now(timezone.utc)
    eligible = [Log.attempt_number == 1]
    for number, delay in enumerate(RETRY_DELAYS, start=2):
        eligible.append(and_(Log.attempt_number == number,
                             Log.updated_at <= now - timedelta(seconds=delay)))
    earlier = aliased(Log)
    blocked = exists().where(earlier.merchant_id == Log.merchant_id,
                             earlier.tracking_number == Log.tracking_number,
                             earlier.delivery_status == "pending", earlier.id < Log.id)
    query = select(Log).where(Log.delivery_status == "pending", or_(*eligible), ~blocked)
    if scope is not None:
        query = query.where(Log.merchant_id == scope[0], Log.tracking_number == scope[1])
    row = await session.scalar(query.order_by(Log.id).limit(1).with_for_update(skip_locked=True))
    if row is None:
        return False
    config = await get_config(session, row.merchant_id)
    if not subscribed(config, row.event_type) or config.target_url != row.target_url:
        row.delivery_status, row.status_text = "skipped", "Subscription changed"
        return True
    transient = await attempt(row, config)
    if transient and row.attempt_number <= len(RETRY_DELAYS):
        # Preserve this attempt and keep the oldest pending row's ID for ordered retries.
        history = Log(**{name: getattr(row, name) for name in (
            "merchant_id", "delivery_id", "tracking_number", "target_url", "event_type",
            "attempt_number", "delivery_status", "payload_summary", "status_text", "status_code",
            "error_message", "duration_ms")})
        session.add(history)
        row.attempt_number += 1
        row.delivery_status, row.status_text = "pending", "Retry queued"
        row.status_code, row.error_message, row.duration_ms = None, None, 0
        row.updated_at = now
    return True


async def process_due(limit=1, scope=None):
    """Bounded, transaction-per-attempt processing for serverless invocations."""
    factory = get_session_factory()
    if factory is None:
        raise HTTPException(503, "Webhook database unavailable.")
    processed = 0
    for _ in range(limit):
        async with factory.begin() as session:
            sent = await dispatch_one(session, scope=scope)
        if not sent:
            break
        processed += 1
    return processed


async def after_request_commit(session):
    scopes = session.info.pop("webhook_queued", set())
    if not scopes or not os.getenv("VERCEL"):
        return
    try:
        await asyncio.wait_for(process_due(scope=next(iter(scopes))), timeout=12)
    except Exception:
        logger.exception("Immediate webhook processing failed; queued event remains available")


async def worker():
    while True:
        try:
            factory = get_session_factory()
            if factory:
                async with factory.begin() as session:
                    sent = await dispatch_one(session)
                if sent:
                    continue
        except Exception:
            logger.exception("Merchant webhook worker could not process the queue")
            await asyncio.sleep(10)
        await asyncio.sleep(1)


def log_view(row):
    return dict(id=str(row.id), event=row.event_type, tracking_number=row.tracking_number or "",
                status=row.status_code, status_text=row.status_text, timestamp=row.updated_at.isoformat(),
                duration_ms=row.duration_ms, payload_summary=row.payload_summary or "",
                response_body=row.response_body)


async def recent_logs(session, merchant_id, limit):
    rows = await session.scalars(select(Log).where(Log.merchant_id == merchant_id)
                                .order_by(Log.updated_at.desc(), Log.id.desc()).limit(limit))
    return [log_view(row) for row in rows]


async def test_delivery(session, merchant_id, event, tracking):
    config = await get_config(session, merchant_id)
    if not config or not config.target_url:
        raise HTTPException(409, "Save a webhook endpoint first.")
    if event not in EVENTS:
        raise HTTPException(422, "Unknown webhook event.")
    row = make_delivery(config, tracking or "TEST-PARCEL", event, test=True)
    await attempt(row, config)
    session.add(row)
    await session.flush()
    return row
