"""Run with pytest-asyncio and aiosqlite. No external systems are contacted."""
import hashlib
import hmac
import json
import socket
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db, get_optional_db
from app.main import app
from app.modules.auth.dependencies import get_authenticated_courier, get_verified_token_claims
from app.modules.couriers.models import Courier
from app.modules.dispatch.models import DispatchAssignment
from app.modules.merchants.models import ApprovalStatus, Merchant
from app.modules.parcels.models import Parcel, ParcelStatusHistory
from app.modules.users.models import User, UserRole
from app.modules.webhooks import service, transport

API = "/api/v1"
PORTAL = f"{API}/merchants/me/webhooks"
TARGET = "https://merchant.example/events"


@pytest_asyncio.fixture
async def db(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.sqlite'}")
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with factory.begin() as session:
        for owner in (1, 2):
            session.add(User(id=owner + 20, full_name="Merchant", email=f"m{owner}@example.org",
                             role=UserRole.MERCHANT, hashed_password="unused"))
            session.add(Merchant(id=owner, user_id=owner + 20, business_name=f"Merchant {owner}",
                                 registration_number=f"registration-{owner}", contact_phone="12345",
                                 business_address="Colombo", approval_status=ApprovalStatus.APPROVED,
                                 api_key=f"merchant-key-{owner}"))
        session.add(Courier(id=7, user_id=77, vehicle_type="van"))
    async def session_dependency():
        async with factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise
    monkeypatch.setattr(settings, "WEBHOOK_ENCRYPTION_KEY", Fernet.generate_key().decode())
    original = app.dependency_overrides.copy()
    app.dependency_overrides.update({get_db: session_dependency, get_optional_db: session_dependency,
        get_verified_token_claims: lambda: {"email": "m1@example.org"},
        get_authenticated_courier: lambda: Courier(id=7)})
    try:
        yield factory
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original)
        await engine.dispose()


async def configure(client, events=service.EVENTS):
    response = await client.put(PORTAL, json={"targetUrl": TARGET, "isActive": True,
                                             "subscribedEvents": list(events)})
    assert response.status_code == 200, response.text
    return response.json()["secretKey"]


async def order(client, db, owner=1):
    response = await client.post(f"{API}/merchants/deliveries",
        headers={"X-API-Key": f"merchant-key-{owner}"}, json={
            "recipient_name": "Recipient", "recipient_phone": "+94771234567",
            "delivery_address": "1 Main Road", "delivery_city": "Colombo"})
    assert response.status_code == 201, response.text
    tracking = response.json()["tracking_number"]
    async with db.begin() as session:
        parcel = await session.scalar(select(Parcel).where(Parcel.tracking_number == tracking))
        session.add(DispatchAssignment(courier_id=7, parcel_id=parcel.id))
        return tracking, parcel.id


async def drain(db):
    count = 0
    async with db.begin() as session:
        while await service.dispatch_one(session):
            count += 1
            await session.flush()
    return count


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["success", "failure"])
async def test_order_to_courier_result(async_client, db, monkeypatch, outcome):
    secret = await configure(async_client)
    tracking, parcel_id = await order(async_client, db)
    await order(async_client, db, owner=2)
    endpoint = f"{API}/couriers/courier/parcels/{tracking}"
    for state in ("picked_up", "in_transit", "out_for_delivery"):
        response = await async_client.patch(endpoint + "/status", json={"status": state})
        assert response.status_code == 200, response.text
    if outcome == "success":
        async with db.begin() as session:
            parcel = await session.get(Parcel, parcel_id)
            session.add(ParcelStatusHistory(parcel_id=parcel_id, status=parcel.status,
                                            proof_reference="proof", proof_public_id="stored"))
        data = {"recipient_name": "Recipient", "confirmed": True}
        last = "delivered"
    else:
        data = {"failure_reason": "recipient_unavailable", "confirmed": True}
        last = "failed"
    result = await async_client.post(endpoint + "/delivery-result/" + outcome, json=data)
    assert result.status_code == 200, result.text
    received = []
    def receiver(request):
        body = request.content
        expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        assert request.headers["X-NexDrop-Signature"] == "sha256=" + expected
        payload = json.loads(body)
        assert payload["id"] == request.headers["X-NexDrop-Delivery"]
        assert payload["event"] == request.headers["X-NexDrop-Event"]
        assert request.headers["Host"] == "merchant.example"
        assert request.extensions["sni_hostname"] == "merchant.example"
        assert payload["data"]["tracking_number"] == tracking
        received.append(payload)
        return httpx.Response(204)
    import asyncio
    async def resolve(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", 443))]
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
    client_class = httpx.AsyncClient
    monkeypatch.setattr(transport.httpx, "AsyncClient",
                        lambda **kw: client_class(transport=httpx.MockTransport(receiver), **kw))
    assert await drain(db) == 5
    assert [p["data"]["status"] for p in received] == [
        "created", "picked_up", "in_transit", "out_for_delivery", last]
    if last == "failed":
        assert received[-1]["data"]["failure_reason"] == "recipient_unavailable"
    logs = (await async_client.get(PORTAL + "/logs")).json()
    assert len(logs) == 5 and all(row["status"] == 204 for row in logs)


@pytest.mark.asyncio
async def test_retries_keep_id_order_and_attempt_log(async_client, db, monkeypatch):
    await configure(async_client)
    tracking, parcel_id = await order(async_client, db)
    path = f"{API}/parcels/{parcel_id}/status"
    for _ in range(2):
        assert (await async_client.patch(path, json={"status": "picked_up"})).status_code == 200
    calls = []
    async def post(url, body, event, delivery_id, secret):
        calls.append((body, event, delivery_id))
        return 503 if len(calls) == 1 else 202
    monkeypatch.setattr(service, "send_signed", post)
    assert await drain(db) == 1
    async with db.begin() as session:
        pending = await session.scalar(select(service.Log).where(service.Log.attempt_number == 2))
        pending.updated_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    assert await drain(db) == 2
    assert calls[0] == calls[1] and calls[2][1] == "order.picked_up"
    statuses = [r["status"] for r in (await async_client.get(PORTAL + "/logs")).json()]
    assert sorted(statuses) == [202, 202, 503]


@pytest.mark.asyncio
async def test_ownership_unsubscribed_disabled_and_rollback(async_client, db):
    await configure(async_client, ["order.delivered"])
    assert (await async_client.get(f"{API}/merchants/2/webhooks")).status_code == 403
    assert (await async_client.get(f"{API}/webhooks/merchant/2/logs")).status_code == 403
    tracking, parcel_id = await order(async_client, db)
    async with db() as session:
        parcel = await session.get(Parcel, parcel_id)
        await service.queue_event(session, parcel, "order.delivered")
        await session.flush()
        await session.rollback()
    assert await drain(db) == 0
    await async_client.put(PORTAL, json={"isActive": False})
    await async_client.patch(f"{API}/parcels/{parcel_id}/status", json={"status": "delivered"})
    assert await drain(db) == 0


@pytest.mark.asyncio
async def test_customer_cancellation_and_test_ping_failure(async_client, db, monkeypatch):
    await configure(async_client, ["order.failed"])
    _, parcel_id = await order(async_client, db)
    response = await async_client.patch(f"{API}/parcels/{parcel_id}/status", json={"status": "cancelled"})
    assert response.status_code == 200 and await drain(db) == 0
    async def offline(*args):
        raise httpx.ConnectTimeout("timeout")
    monkeypatch.setattr(service, "send_signed", offline)
    result = (await async_client.post(PORTAL + "/test", json={})).json()
    assert result["log"]["status"] is None
    assert result["log"]["statusText"] == "Connection failed"


@pytest.mark.asyncio
async def test_private_destination_refused_before_connect(monkeypatch):
    import asyncio
    async def private(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 443))]
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", private)
    with pytest.raises(ValueError, match="public"):
        await transport.send_signed(TARGET, b"{}", "order.created", "wh-test", "secret")


@pytest.mark.asyncio
async def test_warehouse_and_dispatch_use_same_event_queue(async_client, db):
    from app.modules.warehouses.models import Warehouse
    await configure(async_client)
    tracking, parcel_id = await order(async_client, db)
    async with db.begin() as session:
        session.add(Warehouse(id=3, name="Hub", address="Main Road", city="Kandy", contact_number="1234"))
    for action, data in (
        ("receive", {"parcel_id": parcel_id, "warehouse_id": 3}),
        ("handover", {"parcel_id": parcel_id, "warehouse_id": 3, "courier_id": 7}),
    ):
        response = await async_client.post(f"{API}/dispatch/warehouse/{action}", json=data)
        assert response.status_code == 200, response.text
    response = await async_client.patch(f"{API}/dispatch/active-deliveries/{parcel_id}/status",
                                       json={"status": "delivered"})
    assert response.status_code == 200, response.text
    logs = (await async_client.get(PORTAL + "/logs")).json()
    assert [row["event"] for row in reversed(logs)] == [
        "order.created", "order.in_transit", "order.out_for_delivery", "order.delivered"]


@pytest.mark.asyncio
async def test_two_configured_merchants_and_rejected_result(async_client, db, monkeypatch):
    a_secret = await configure(async_client)
    async with db.begin() as session:
        other = await service.save_config(session, 2, {"target_url": "https://another.example/hook",
                        "is_active": True, "subscribed_events": ["order.created"]})
        b_secret = service.signing_secret(other)
    a, _ = await order(async_client, db)
    b, _ = await order(async_client, db, owner=2)
    response = await async_client.post(f"{API}/couriers/courier/parcels/{a}/delivery-result/failure",
                       json={"failure_reason": "unreachable", "confirmed": False})
    assert response.status_code in (409, 422)
    sent = []
    async def receiver(url, body, event, delivery_id, key):
        sent.append((url, json.loads(body)["data"]["tracking_number"], key))
        return 200
    monkeypatch.setattr(service, "send_signed", receiver)
    assert await drain(db) == 2
    assert sent == [(TARGET, a, a_secret), ("https://another.example/hook", b, b_secret)]
    assert a_secret != b_secret


@pytest.mark.asyncio
async def test_retry_exhaustion_and_permanent_failure(async_client, db, monkeypatch):
    await configure(async_client)
    await order(async_client, db)
    calls = []
    async def unavailable(url, body, event, delivery_id, key):
        calls.append(delivery_id)
        return 503
    monkeypatch.setattr(service, "send_signed", unavailable)
    for _ in range(4):
        async with db.begin() as session:
            pending = await session.scalar(select(service.Log).where(service.Log.delivery_status == "pending"))
            pending.updated_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        assert await drain(db) == 1
    assert await drain(db) == 0 and len(set(calls)) == 1
    await order(async_client, db)
    async def rejected(*args):
        return 400
    monkeypatch.setattr(service, "send_signed", rejected)
    assert await drain(db) == 1
    async with db() as session:
        assert await session.scalar(select(service.Log.id).where(service.Log.delivery_status == "pending")) is None


@pytest.mark.asyncio
async def test_second_courier_api_and_real_cancellation(async_client, db):
    from app.modules.customers.repository import CustomerRepository
    await configure(async_client)
    tracking, parcel_id = await order(async_client, db)
    response = await async_client.patch(f"{API}/courier/deliveries/{parcel_id}/status", json={"status": "picked_up"})
    assert response.status_code == 200, response.text
    other, _ = await order(async_client, db)
    async with db.begin() as session:
        assert await CustomerRepository(session).cancel_parcel(other)
    logs = (await async_client.get(PORTAL + "/logs")).json()
    assert {row["event"] for row in logs if row["trackingNumber"] == tracking} == {"order.created", "order.picked_up"}
    assert {row["event"] for row in logs if row["trackingNumber"] == other} == {"order.created", "order.cancelled"}


@pytest.mark.asyncio
async def test_portal_order_and_duplicate_delivery_failure_rollback(async_client, db, monkeypatch):
    await configure(async_client)
    response = await async_client.post(f"{API}/merchants/me/orders", json={
        "recipientName": "Recipient", "recipientPhone": "+94771234567",
        "deliveryAddress": "3 High St", "deliveryCity": "Kandy", "weightKg": 1,
        "isPrepaid": True})
    assert response.status_code == 201, response.text
    tracking = response.json()["trackingNumber"]
    rows = (await async_client.get(PORTAL + "/logs")).json()
    assert len(rows) == 1 and rows[0]["trackingNumber"] == tracking
    from app.modules.merchants import routes
    from sqlalchemy.exc import IntegrityError
    tracking, _ = await order(async_client, db)
    number = int(tracking.split("-")[-1]) - 100000
    monkeypatch.setattr(routes.secrets, "randbelow", lambda _: number)
    with pytest.raises(IntegrityError):
        await order(async_client, db)
    rows = (await async_client.get(PORTAL + "/logs")).json()
    assert len(rows) == 2
