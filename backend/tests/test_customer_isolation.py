"""
Multi-account isolation tests for customer parcels, dashboard summary, and tracking.
Ensures each authenticated customer account only sees and manages their own parcels.
"""

import pytest
from httpx import AsyncClient, ASGITransport

from app.core.auth import create_token_for_user
from app.db.session import get_optional_db
from app.main import app
from app.modules.customers import routes as customer_routes
from app.modules.users.models import UserRole


@pytest.fixture
def isolated_customer_app():
    """Override DB with None so tests run deterministically offline against route isolation logic."""
    previous_parcels = list(customer_routes._MOCK_CUSTOMER_PARCELS)
    previous_profiles = dict(customer_routes._IN_MEMORY_CUSTOMER_PROFILES)
    previous_addresses = dict(customer_routes._IN_MEMORY_CUSTOMER_ADDRESSES)
    customer_routes._MOCK_CUSTOMER_PARCELS.clear()
    customer_routes._IN_MEMORY_CUSTOMER_PROFILES.clear()
    customer_routes._IN_MEMORY_CUSTOMER_ADDRESSES.clear()

    async def _no_db():
        yield None

    app.dependency_overrides[get_optional_db] = _no_db
    try:
        yield app
    finally:
        app.dependency_overrides.pop(get_optional_db, None)
        customer_routes._MOCK_CUSTOMER_PARCELS[:] = previous_parcels
        customer_routes._IN_MEMORY_CUSTOMER_PROFILES.clear()
        customer_routes._IN_MEMORY_CUSTOMER_PROFILES.update(previous_profiles)
        customer_routes._IN_MEMORY_CUSTOMER_ADDRESSES.clear()
        customer_routes._IN_MEMORY_CUSTOMER_ADDRESSES.update(previous_addresses)


@pytest.mark.asyncio
async def test_customer_parcels_and_summary_isolated_per_account(isolated_customer_app):
    token_luka = create_token_for_user(
        user_id="sub-luka",
        role=UserRole.CUSTOMER,
        email="luka@example.com",
    )
    token_amara = create_token_for_user(
        user_id="sub-amara",
        role=UserRole.CUSTOMER,
        email="amara@example.com",
    )

    transport = ASGITransport(app=isolated_customer_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Unauthenticated / legacy default user creates a parcel
        unauth_create = await client.post(
            "/api/v1/customers/customer/parcels",
            json={
                "recipient_name": "Default Recipient",
                "recipient_phone": "+94770000001",
                "delivery_address": "1 Test Rd",
                "delivery_city": "Colombo",
                "weight_kg": 1.0,
                "fee": 350.0,
            },
        )
        assert unauth_create.status_code == 201
        default_tid = unauth_create.json()["tracking_id"]

        # Luka creates his own parcel
        luka_create = await client.post(
            "/api/v1/customers/customer/parcels",
            headers={"Authorization": f"Bearer {token_luka}"},
            json={
                "recipient_name": "Luka Recipient",
                "recipient_phone": "+94771112222",
                "delivery_address": "10 Beach Rd",
                "delivery_city": "Galle",
                "weight_kg": 2.0,
                "fee": 500.0,
            },
        )
        assert luka_create.status_code == 201
        luka_tid = luka_create.json()["tracking_id"]

        # Luka's summary and parcel list contain ONLY Luka's 1 parcel
        luka_summary = await client.get(
            "/api/v1/customers/customer/dashboard/summary",
            headers={"Authorization": f"Bearer {token_luka}"},
        )
        assert luka_summary.status_code == 200
        assert luka_summary.json()["totals"]["total_orders"] == 1
        assert luka_summary.json()["totals"]["pending"] == 1

        luka_list = await client.get(
            "/api/v1/customers/customer/parcels",
            headers={"Authorization": f"Bearer {token_luka}"},
        )
        assert luka_list.status_code == 200
        assert luka_list.json()["total"] == 1
        assert luka_list.json()["items"][0]["tracking_id"] == luka_tid
        assert luka_list.json()["items"][0]["recipient_name"] == "Luka Recipient"

        # Amara has booked nothing: her summary and list must be 0
        amara_summary = await client.get(
            "/api/v1/customers/customer/dashboard/summary",
            headers={"Authorization": f"Bearer {token_amara}"},
        )
        assert amara_summary.status_code == 200
        assert amara_summary.json()["totals"]["total_orders"] == 0

        amara_list = await client.get(
            "/api/v1/customers/customer/parcels",
            headers={"Authorization": f"Bearer {token_amara}"},
        )
        assert amara_list.status_code == 200
        assert amara_list.json()["total"] == 0
        assert amara_list.json()["items"] == []

        # Amara cannot view or cancel Luka's or default user's parcels
        assert (
            await client.get(
                f"/api/v1/customers/customer/parcels/{luka_tid}",
                headers={"Authorization": f"Bearer {token_amara}"},
            )
        ).status_code == 404
        assert (
            await client.get(
                f"/api/v1/customers/customer/parcels/{default_tid}",
                headers={"Authorization": f"Bearer {token_amara}"},
            )
        ).status_code == 404
        assert (
            await client.post(
                f"/api/v1/customers/customer/parcels/{luka_tid}/cancel",
                headers={"Authorization": f"Bearer {token_amara}"},
                json={"reason": "Unauthorized attempt"},
            )
        ).status_code == 404

        # Luka can view and cancel his own parcel
        luka_detail = await client.get(
            f"/api/v1/customers/customer/parcels/{luka_tid}",
            headers={"Authorization": f"Bearer {token_luka}"},
        )
        assert luka_detail.status_code == 200
        assert luka_detail.json()["tracking_id"] == luka_tid

        luka_cancel = await client.post(
            f"/api/v1/customers/customer/parcels/{luka_tid}/cancel",
            headers={"Authorization": f"Bearer {token_luka}"},
            json={"reason": "Customer cancelled"},
        )
        assert luka_cancel.status_code == 200
        assert luka_cancel.json()["status"] == "cancelled"
