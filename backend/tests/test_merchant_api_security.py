import pytest
from httpx import AsyncClient
from tests.test_merchant_webhook_flow import db, order
from app.modules.webhooks.service import compute_hmac_signature


@pytest.mark.asyncio
async def test_api_key_missing_fails(async_client: AsyncClient):
    """Calling secure delivery API without an API key must return 401 Unauthorized."""
    resp = await async_client.post(
        "/api/v1/merchants/deliveries",
        json={
            "recipient_name": "Kasun Perera",
            "recipient_phone": "+94771234567",
            "delivery_address": "45 Galle Road",
            "delivery_city": "Colombo",
        },
    )
    assert resp.status_code == 401
    assert "Missing API authentication credentials" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_api_key_invalid_fails(async_client: AsyncClient, db):
    """Calling secure delivery API with invalid key must return 401."""
    resp = await async_client.post(
        "/api/v1/merchants/deliveries",
        headers={"X-API-Key": "nd_live_invalid_key_12345"},
        json={
            "recipient_name": "Kasun Perera",
            "recipient_phone": "+94771234567",
            "delivery_address": "45 Galle Road",
            "delivery_city": "Colombo",
        },
    )
    assert resp.status_code == 401
    assert "Invalid API key" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_verify_key_endpoint(async_client: AsyncClient, db):
    """Verify key verification endpoint identifies live and test keys."""
    resp = await async_client.post(
        "/api/v1/merchants/verify-key",
        json={"api_key": "merchant-key-1"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["valid"] is True
    assert data["key_mode"] == "live"


@pytest.mark.asyncio
async def test_oauth_token_exchange(async_client: AsyncClient, db):
    """Verify OAuth 2.0 client credentials grant issues a Bearer token."""
    creds = (await async_client.get("/api/v1/merchants/me/credentials")).json()
    resp = await async_client.post(
        "/api/v1/merchants/oauth/token",
        json={
            "grant_type": "client_credentials",
            "client_id": creds["clientId"],
            "client_secret": creds["clientSecret"],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 86400
    result = await async_client.get("/api/v1/merchants/deliveries", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert result.status_code == 200 and result.json() == []


@pytest.mark.asyncio
async def test_create_delivery_without_database(async_client: AsyncClient, monkeypatch):
    """Delivery creation requires persistence, even when a key is supplied."""
    monkeypatch.setattr("app.db.session.get_session_factory", lambda: None)
    resp = await async_client.post(
        "/api/v1/merchants/deliveries",
        headers={"X-API-Key": "test-key-for-unavailable-database"},
        json={
            "recipient_name": "Nimal Siripala",
            "recipient_phone": "+94779876543",
            "delivery_address": "12 Kandy Road",
            "delivery_city": "Kandy",
            "weight_kg": 2.0,
            "cod_amount": 1500.0,
        },
    )
    assert resp.status_code == 503
    assert "database" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_webhook_hmac_signature():
    """Verify HMAC-SHA256 signature algorithm."""
    secret = "whsec_test_secret_123"
    payload = b'{"event":"order.picked_up"}'
    sig = compute_hmac_signature(secret, payload)
    assert sig.startswith("sha256=")
    assert len(sig) == 7 + 64  # 'sha256=' + 64 hex chars


@pytest.mark.asyncio
async def test_webhook_test_ping_requires_merchant_session(async_client: AsyncClient):
    response = await async_client.post("/api/v1/webhooks/test-ping", json={
        "target_url": "https://merchant.example/events", "event": "order.delivered"
    })
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_webhook_logs_require_merchant_session(async_client: AsyncClient):
    response = await async_client.get("/api/v1/webhooks/merchant/1/logs")
    assert response.status_code == 401

@pytest.mark.asyncio
@pytest.mark.parametrize("mode,other", [("live", "test"), ("test", "live")])
async def test_key_rotation_persists_and_only_replaces_selected_key(async_client, db, mode, other):
    base = "/api/v1/merchants/me/credentials"
    before = (await async_client.get(base)).json()
    rotation = await async_client.post(base + "/regenerate", json={"key_type": mode})
    assert rotation.status_code == 200
    after = (await async_client.get(base)).json()
    assert rotation.json() == after
    field = mode + "Key"
    assert before[field] != after[field]
    assert before[other + "Key"] == after[other + "Key"]
    for key, valid in [(before[field], False), (after[field], True)]:
        verification = await async_client.post("/api/v1/merchants/verify-key", json={"api_key": key})
        assert verification.json()["valid"] is valid
        deliveries = await async_client.get("/api/v1/merchants/deliveries", headers={"X-API-Key": key})
        assert deliveries.status_code == (200 if valid else 401)


@pytest.mark.asyncio
async def test_other_merchant_parcel_and_credentials_are_isolated(async_client, db):
    from sqlalchemy import select
    from app.modules.parcels.models import Parcel
    await order(async_client, db, owner=2)
    async with db.begin() as session:
        parcel = await session.scalar(select(Parcel).where(Parcel.merchant_id == 2))
        parcel.sender_id = 21  # Same numeric sender as the first merchant
        tracking = parcel.tracking_number
    base = "/api/v1/merchants"
    key = {"X-API-Key": "merchant-key-1"}
    assert (await async_client.get(base + "/deliveries", headers=key)).json() == []
    assert (await async_client.get(base + "/deliveries/" + tracking, headers=key)).status_code == 404
    assert (await async_client.get(base + "/me/orders/" + tracking)).status_code == 404
    assert (await async_client.get(base + "/2/credentials")).status_code == 403
    assert (await async_client.post(base + "/2/credentials/regenerate", json={"key_type": "live"})).status_code == 403


@pytest.mark.asyncio
async def test_admin_merchant_operations_require_admin_session(async_client, db):
    for route in ["/merchants", "/admin/merchants", "/merchants/pending", "/merchants/1/detail"]:
        assert (await async_client.get("/api/v1" + route)).status_code == 401
    response = await async_client.patch("/api/v1/merchants/1/approval", json={"status": "approved"})
    assert response.status_code == 401

@pytest.mark.asyncio
async def test_approval_issues_usable_credentials(async_client, db, monkeypatch):
    import httpx
    from app.modules.admin import auth
    from app.modules.merchants.models import Merchant, ApprovalStatus
    from app.modules.users.models import User

    async with db.begin() as session:
        merchant = await session.get(Merchant, 2)
        merchant.approval_status = ApprovalStatus.PENDING
        merchant.api_key = None
        user = await session.get(User, merchant.user_id)
        user.is_active = False

    async def admin_identity(*args, **kwargs):
        return httpx.Response(200, json={"email": "admin@example.org", "app_metadata": {"role": "admin"}})

    monkeypatch.setattr(auth, "auth_request", admin_identity)
    response = await async_client.patch("/api/v1/merchants/2/approval",
        headers={"Authorization": "Bearer test-session"}, json={"status": "approved"})
    assert response.status_code == 200
    async with db() as session:
        merchant = await session.get(Merchant, 2)
        assert merchant.api_key and merchant.test_api_key and merchant.client_secret and merchant.client_id
        assert (await session.get(User, merchant.user_id)).is_active
        response = await async_client.get("/api/v1/merchants/deliveries", headers={"X-API-Key": merchant.api_key})
        assert response.status_code == 200


@pytest.mark.asyncio
async def test_daily_api_usage_increments_and_persists(async_client, db):
    before = (await async_client.get("/api/v1/merchants/me/credentials")).json()
    assert before["usedToday"] == 0

    created = await async_client.post(
        "/api/v1/merchants/deliveries",
        headers={"X-API-Key": before["liveKey"]},
        json={
            "recipient_name": "Nimal Perera",
            "recipient_phone": "+94771234567",
            "delivery_address": "12 Galle Road",
            "delivery_city": "Colombo",
        },
    )
    assert created.status_code == 201

    after_create = (await async_client.get("/api/v1/merchants/me/credentials")).json()
    assert after_create["usedToday"] == 1

    listed = await async_client.get(
        "/api/v1/merchants/deliveries",
        headers={"X-API-Key": before["liveKey"]},
    )
    assert listed.status_code == 200

    after_list = (await async_client.get("/api/v1/merchants/me/credentials")).json()
    assert after_list["usedToday"] == 2
