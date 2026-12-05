from fastapi import HTTPException

import hashlib
import hmac
import secrets
import logging
import random
from datetime import datetime, timezone
from app.modules.merchants.security import DAILY_API_RATE_LIMIT
from typing import Optional, List, Dict, Any, Tuple

from sqlalchemy import select, or_, func, cast, String
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.merchants.models import Merchant, ApprovalStatus
from app.modules.parcels.models import Parcel, ParcelStatus, DeliveryMethod, CurrentLocationType
from app.modules.merchants.schemas import (
    MerchantRegisterRequest,
    MerchantCreate,
    MerchantOrderCreate,
    MerchantOrderResponse,
    MerchantOrderStatusUpdate,
    MerchantKpisResponse,
    ApiCredentialsResponse,
    WebhookConfigResponse,
    WebhookConfigUpdate,
    WebhookDeliveryLogResponse,
    WebhookTestResponse,
    MerchantDashboardSummaryResponse,
)
from app.modules.merchants.repository import MerchantRepository
from app.modules.users.models import User, UserRole
from app.modules.users.repository import UserRepository
from app.modules.webhooks import service as webhooks

logger = logging.getLogger(__name__)


def merchant_pickup_address(merchant: Merchant) -> str:
    address = (merchant.business_address or "").strip()
    if not address:
        raise HTTPException(422, "Add a Business Address to your merchant profile before booking a pickup.")
    return address


# ---------------------------------------------------------------------------
# Seed / In-Memory Mock Store
# Keeps full functionality working when database is offline or in dev/demo mode.
# ---------------------------------------------------------------------------

_DEFAULT_MERCHANT_RECORD: Dict[str, Any] = {
    "id": 1,
    "user_id": 1,
    "merchant_code": "MER-000001",
    "business_name": "Merchant Account",
    "registration_number": "BR-000001",
    "contact_phone": "+94 77 000 0000",
    "business_address": "Colombo, Sri Lanka",
    "business_type": "retail",
    "website_url": "https://example.com",
    "approval_status": ApprovalStatus.APPROVED,
    "rejection_reason": None,
    "live_key": "nd_live_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6",
    "test_key": "nd_test_1a2b3c4d5e6f7g8h9i0j1k2l3m4n5o6p",
    "client_id": "nexdrop_app_merchant_1",
    "client_secret": "sec_demo_secret_key_12345",
    "rate_limit_per_day": 10000,
    "used_today": 0,
    "created_at": datetime.now(timezone.utc).isoformat(),
    "updated_at": datetime.now(timezone.utc).isoformat(),
}

_MOCK_MERCHANTS: Dict[int, Dict[str, Any]] = {
    1: _DEFAULT_MERCHANT_RECORD,
}

_MOCK_ORDERS: List[Dict[str, Any]] = []

class MerchantService:
    def __init__(
        self,
        repository: Optional[MerchantRepository] = None,
        current_user_email: Optional[str] = None,
    ):
        self.repository = repository
        self.current_user_email = current_user_email

    # ------------------------------------------------------------------
    # ID Resolution Helper
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_merchant_id(merchant_id_str: str) -> Optional[int]:
        """Resolve 'me', 'MER-000002', or plain integer string into numeric ID."""
        if not merchant_id_str:
            return None
        if merchant_id_str == "me":
            if _MOCK_MERCHANTS:
                return list(_MOCK_MERCHANTS.keys())[-1]
            return 1
        clean = merchant_id_str.upper().replace("MER-", "").lstrip("0")
        try:
            return int(clean) if clean else None
        except ValueError:
            return None

    @staticmethod
    def _format_merchant_dict(db_m: Merchant) -> Dict[str, Any]:
        return {
            "id": db_m.id,
            "user_id": db_m.user_id,
            "merchant_code": f"MER-{db_m.id:06d}",
            "business_name": db_m.business_name,
            "registration_number": db_m.registration_number,
            "contact_phone": db_m.contact_phone,
            "business_address": db_m.business_address,
            "business_type": db_m.business_type,
            "website_url": db_m.website_url,
            "approval_status": db_m.approval_status,
            "rejection_reason": db_m.rejection_reason,
            "live_key": db_m.api_key or "",
            "test_key": getattr(db_m, "test_api_key", None) or "",
            "client_id": getattr(db_m, "client_id", None) or f"nexdrop_app_{db_m.id}",
            "client_secret": getattr(db_m, "client_secret", None) or "",
            "rate_limit_per_day": DAILY_API_RATE_LIMIT,
            "used_today": (
                int(getattr(db_m, "api_requests_today", 0) or 0)
                if getattr(db_m, "api_requests_date", None) == datetime.now(timezone.utc).date()
                else 0
            ),
        }

    # ------------------------------------------------------------------
    # Merchant Profile & Registration
    # ------------------------------------------------------------------

    @staticmethod
    def _hash_password(plain: str) -> str:
        return hashlib.sha256(plain.encode()).hexdigest()

    async def get_merchant(self, merchant_id: int) -> Optional[Merchant]:
        if self.repository:
            return await self.repository.get_by_id(merchant_id)

        # Fallback to in-memory store
        mock = _MOCK_MERCHANTS.get(merchant_id)
        if mock:
            m = Merchant(
                id=mock["id"],
                user_id=mock["user_id"],
                business_name=mock["business_name"],
                registration_number=mock["registration_number"],
                contact_phone=mock["contact_phone"],
                business_address=mock["business_address"],
                business_type=mock.get("business_type"),
                website_url=mock.get("website_url"),
                approval_status=mock["approval_status"],
                rejection_reason=mock.get("rejection_reason"),
                api_key=mock.get("live_key"),
            )
            return m
        return None

    async def get_merchant_by_identifier(self, identifier: str) -> Optional[Dict[str, Any]]:
        """Look up merchant dictionary by numeric ID, MER code, email, or 'me'."""
        if not identifier:
            return None

        if self.repository:
            if identifier == "me":
                identifier = self.current_user_email or ""
            if "@" in identifier:
                record = await self.repository.session.scalar(
                    select(Merchant).join(User, Merchant.user_id == User.id)
                    .where(func.lower(User.email) == identifier.strip().lower())
                )
            else:
                merchant_id = self._resolve_merchant_id(identifier)
                record = await self.repository.get_by_id(merchant_id) if merchant_id else None
            return self._format_merchant_dict(record) if record else None

        if "@" in identifier:
            return next((m for m in _MOCK_MERCHANTS.values()
                         if m.get("email", "").lower() == identifier.strip().lower()), None)
        return _MOCK_MERCHANTS.get(self._resolve_merchant_id(identifier))

    async def register_merchant(
        self,
        payload: MerchantRegisterRequest,
        session: Optional[AsyncSession] = None,
    ) -> Dict[str, Any]:
        """
        Atomically register a new merchant application.
        Works seamlessly with database or in-memory fallback.
        """
        # Guard: Check registration number and email uniqueness in mock store
        for m in _MOCK_MERCHANTS.values():
            if m.get("registration_number") == payload.registration_number:
                raise ValueError(
                    f"Business registration number '{payload.registration_number}' is already registered."
                )
            if m.get("email") and m.get("email").lower() == payload.email.lower():
                raise ValueError(
                    f"An account with email '{payload.email}' has already registered as a merchant. Only one merchant registration is permitted per account."
                )

        new_id = max(_MOCK_MERCHANTS.keys(), default=0) + 1
        merchant_code = f"MER-{new_id:06d}"

        # If DB session is provided, attempt to persist to DB
        if session and self.repository:
            try:
                existing_user = await session.scalar(select(User).where(
                    func.lower(User.email) == payload.email.lower()).with_for_update())
                if existing_user and (existing_user.role != UserRole.UNASSIGNED or not existing_user.is_active):
                    raise ValueError("This account already has a role or is suspended.")

                existing_reg = await self.repository.get_by_registration_number(payload.registration_number)
                if existing_reg:
                    raise ValueError(
                        f"Business registration number '{payload.registration_number}' is already registered."
                    )

                raw_pw = payload.password if payload.password else secrets.token_urlsafe(24)
                hashed_pw = self._hash_password(raw_pw)
                user = User(
                    email=payload.email,
                    full_name=payload.full_name,
                    contact_phone=payload.direct_phone or payload.contact_phone,
                    hashed_password=hashed_pw,
                    role=UserRole.MERCHANT,
                    is_active=False,
                )
                if existing_user:
                    user = existing_user
                    user.full_name = payload.full_name
                    user.contact_phone = payload.direct_phone or payload.contact_phone
                    user.role = UserRole.MERCHANT
                    user.is_active = False
                else:
                    session.add(user)
                await session.flush()

                db_merchant = Merchant(
                    user_id=user.id,
                    business_name=payload.business_name,
                    registration_number=payload.registration_number,
                    contact_phone=payload.contact_phone,
                    business_address=payload.business_address,
                    business_type=payload.business_type,
                    website_url=payload.website_url,
                    approval_status=ApprovalStatus.PENDING,
                )
                session.add(db_merchant)
                await session.flush()
                await session.refresh(db_merchant)
                return self._format_merchant_dict(db_merchant)
            except Exception:
                await session.rollback()
                raise

        # Record in memory store
        record = {
            "id": new_id,
            "user_id": new_id,
            "merchant_code": merchant_code,
            "email": payload.email,
            "business_name": payload.business_name,
            "registration_number": payload.registration_number,
            "contact_phone": payload.contact_phone,
            "business_address": payload.business_address,
            "business_type": payload.business_type,
            "website_url": payload.website_url,
            "approval_status": ApprovalStatus.PENDING,
            "rejection_reason": None,
            "live_key": f"nd_live_{secrets.token_hex(16)}",
            "test_key": f"nd_test_{secrets.token_hex(16)}",
            "client_id": f"nexdrop_app_{new_id}",
            "client_secret": f"sec_{secrets.token_hex(16)}",
            "rate_limit_per_day": 10000,
            "used_today": 0,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        _MOCK_MERCHANTS[new_id] = record

        logger.info("Merchant registered successfully: %s (ID: %s)", payload.business_name, new_id)
        return record

    async def list_merchants(self, skip: int = 0, limit: int = 100) -> List[Any]:
        if self.repository:
            return await self.repository.list_all(skip=skip, limit=limit)
        return list(_MOCK_MERCHANTS.values())[skip : skip + limit]

    async def get_pending_merchants(self, skip: int = 0, limit: int = 100) -> List[Any]:
        if self.repository:
            return await self.repository.get_by_approval_status(ApprovalStatus.PENDING, skip=skip, limit=limit)
        return [
            m for m in _MOCK_MERCHANTS.values()
            if m.get("approval_status") == ApprovalStatus.PENDING
        ][skip : skip + limit]

    @staticmethod
    def _ensure_credentials(merchant: Merchant) -> None:
        if not merchant.api_key:
            merchant.api_key = f"nd_live_{secrets.token_hex(20)}"
        if not merchant.test_api_key:
            merchant.test_api_key = f"nd_test_{secrets.token_hex(20)}"
        if not merchant.client_id:
            merchant.client_id = f"nexdrop_app_{merchant.id}"
        if not merchant.client_secret:
            merchant.client_secret = secrets.token_urlsafe(32)

    async def approve_merchant(
        self,
        merchant_id: int,
        status: ApprovalStatus,
        rejection_reason: Optional[str] = None,
        session: Optional[AsyncSession] = None,
    ) -> Any:
        if session and self.repository:
            merchant = await session.scalar(select(Merchant).where(
                Merchant.id == merchant_id
            ).with_for_update())
            if merchant is None:
                raise ValueError("Merchant application was not found.")
            if status == ApprovalStatus.APPROVED:
                user = await UserRepository(session).get_by_id(merchant.user_id)
                if user:
                    user.is_active = True
                self._ensure_credentials(merchant)
            return await self.repository.update_approval(merchant, status, rejection_reason)

        # Update in-memory record
        if merchant_id in _MOCK_MERCHANTS:
            _MOCK_MERCHANTS[merchant_id]["approval_status"] = status
            if rejection_reason:
                _MOCK_MERCHANTS[merchant_id]["rejection_reason"] = rejection_reason
            if status == ApprovalStatus.APPROVED and not _MOCK_MERCHANTS[merchant_id].get("live_key"):
                _MOCK_MERCHANTS[merchant_id]["live_key"] = f"nd_live_{secrets.token_hex(16)}"

        return await self.get_merchant(merchant_id)

    # ------------------------------------------------------------------
    # Orders Management
    # ------------------------------------------------------------------

    @staticmethod
    def _parcel_to_order_response(p: Parcel) -> MerchantOrderResponse:
        st_val = p.status.value if hasattr(p.status, "value") else str(p.status)
        order_status = "created" if p.status == ParcelStatus.PENDING else st_val
        created_str = (
            p.created_at.isoformat()
            if hasattr(p, "created_at") and p.created_at
            else datetime.now(timezone.utc).isoformat()
        )
        return MerchantOrderResponse(
            id=str(p.id),
            trackingNumber=p.tracking_number,
            recipientName=p.recipient_name,
            recipientPhone=p.recipient_phone,
            pickupAddress=p.pickup_address,
            deliveryAddress=p.delivery_address,
            deliveryCity=p.delivery_city,
            status=order_status,
            weightKg=float(p.weight_kg),
            dimensions=p.dimensions or "20x15x10 cm",
            codAmount=float(getattr(p, "cod_amount", 0.0) or 0.0),
            isPrepaid=bool(getattr(p, "is_prepaid", True)),
            estimatedDelivery="Pending Dispatch" if p.status == ParcelStatus.PENDING else "In Transit",
            createdAt=created_str,
            specialInstructions=p.special_instructions,
            failureReason=p.failure_reason,
            courierName=None,
            courierPhone=None,
        )

    async def get_orders(
        self,
        merchant_id: str = "me",
        status: Optional[str] = None,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> List[MerchantOrderResponse]:
        """
        List all orders for a merchant with optional status and search filters.
        Queries PostgreSQL parcels table first when DB session is active,
        falling back to in-memory mock store.
        """
        numeric_id = self._resolve_merchant_id(merchant_id)
        if numeric_id is None:
            return []
        if self.repository and self.repository.session:
            stmt = select(Parcel).where(Parcel.merchant_id == numeric_id)

            if status and status.lower() != "all":
                st = status.lower()
                if st == "created":
                    stmt = stmt.where(Parcel.status == ParcelStatus.PENDING)
                else:
                    stmt = stmt.where(func.lower(cast(Parcel.status, String)) == st)

            if search and search.strip():
                term = f"%{search.strip().lower()}%"
                stmt = stmt.where(
                    or_(
                        func.lower(Parcel.tracking_number).like(term),
                        func.lower(Parcel.recipient_name).like(term),
                        func.lower(Parcel.delivery_city).like(term),
                        func.lower(Parcel.recipient_phone).like(term),
                        func.lower(Parcel.delivery_address).like(term),
                    )
                )

            stmt = stmt.order_by(Parcel.created_at.desc()).offset(skip).limit(limit)
            res = await self.repository.session.execute(stmt)
            db_parcels = res.scalars().all()
            # Return isolated DB parcels for this merchant (even if empty [])
            return [self._parcel_to_order_response(p) for p in db_parcels]
        # Fallback to in-memory mock store only when DB is offline
        orders = [
            o for o in _MOCK_ORDERS
            if numeric_id is None or o.get("merchant_id") == numeric_id or str(o.get("merchant_id")) == str(numeric_id)
        ]

        # Filter by status
        if status and status != "all":
            orders = [o for o in orders if o["status"].lower() == status.lower()]

        # Filter by search string
        if search and search.strip():
            q = search.strip().lower()
            orders = [
                o for o in orders
                if q in o["tracking_number"].lower()
                or q in o["recipient_name"].lower()
                or q in o["delivery_city"].lower()
                or q in o["recipient_phone"].lower()
                or (o.get("delivery_address") and q in o["delivery_address"].lower())
            ]

        sliced = orders[skip : skip + limit]
        return [MerchantOrderResponse(**o) for o in sliced]

    async def get_order_by_id_or_tracking(
        self,
        order_id_or_tracking: str,
        owner: int,
    ) -> Optional[MerchantOrderResponse]:
        """Get single order by internal order ID or tracking number."""
        q = order_id_or_tracking.strip()
        if self.repository and self.repository.session:
            conds = [func.lower(Parcel.tracking_number) == q.lower()]
            if q.isdigit():
                conds.append(Parcel.id == int(q))
            parcel = await self.repository.session.scalar(
                select(Parcel).where(Parcel.merchant_id == owner, or_(*conds))
            )
            return self._parcel_to_order_response(parcel) if parcel else None

        q_lower = q.lower()
        for o in _MOCK_ORDERS:
            if o.get("merchant_id") != owner:
                continue
            if o["id"].lower() == q_lower or o["tracking_number"].lower() == q_lower:
                return MerchantOrderResponse(**o)
        return None

    async def create_order(
        self,
        merchant_id: str,
        payload: MerchantOrderCreate,
        merchant: Optional[Merchant] = None,
    ) -> MerchantOrderResponse:
        """
        Create a new delivery order.
        Generates tracking number, initial status, calculates fee,
        persists to PostgreSQL parcels table, and triggers order.created webhook event.
        """
        random_suffix = random.randint(100000, 999999)
        tracking_number = f"ND-LK-{random_suffix}"
        order_id = f"ord-{int(datetime.now().timestamp() * 1000)}"
        now_iso = datetime.now(timezone.utc).isoformat()

        if merchant is not None and self.repository is None:
            raise HTTPException(503, "A database connection is required to create a delivery.")
        if merchant is None and self.repository:
            merchant = await self.repository.get_by_id(int(merchant_id))
            if merchant is None:
                raise HTTPException(404, "Merchant profile was not found.")
        if merchant is not None:
            numeric_merchant_id = merchant.id
            sender_id = merchant.user_id
            pickup_address = merchant_pickup_address(merchant)
        else:
            # In-memory demo orders are never dispatched to couriers.
            numeric_merchant_id = self._resolve_merchant_id(merchant_id)
            pickup_address = None

        # Persist to PostgreSQL parcels table
        if self.repository and self.repository.session:
            try:
                db_parcel = Parcel(
                    tracking_number=tracking_number,
                    sender_id=sender_id,
                    merchant_id=numeric_merchant_id,
                    recipient_name=payload.recipient_name.strip(),
                    recipient_phone=payload.recipient_phone.strip(),
                    delivery_address=payload.delivery_address.strip(),
                    delivery_city=payload.delivery_city.strip(),
                    pickup_address=pickup_address,
                    weight_kg=float(payload.weight_kg),
                    dimensions=payload.dimensions or "20x15x10 cm",
                    status=ParcelStatus.PENDING,
                    cod_amount=float(payload.cod_amount) if not payload.is_prepaid else 0.0,
                    is_prepaid=bool(payload.is_prepaid),
                    special_instructions=payload.special_instructions,
                    delivery_method=DeliveryMethod.DIRECT,
                    current_location_type=CurrentLocationType.SENDER,
                )
                self.repository.session.add(db_parcel)
                await webhooks.queue_event(self.repository.session, db_parcel, "order.created")
                await self.repository.session.commit()
                await self.repository.session.refresh(db_parcel)
                order_id = str(db_parcel.id)
                logger.info("Parcel %s persisted to DB with id=%s, merchant_id=%s", tracking_number, db_parcel.id, numeric_merchant_id)
            except Exception:
                await self.repository.session.rollback()
                raise

        order_dict: Dict[str, Any] = {
            "id": order_id,
            "merchant_id": numeric_merchant_id,
            "pickup_address": pickup_address,
            "tracking_number": tracking_number,
            "recipient_name": payload.recipient_name.strip(),
            "recipient_phone": payload.recipient_phone.strip(),
            "delivery_address": payload.delivery_address.strip(),
            "delivery_city": payload.delivery_city.strip(),
            "status": "created",
            "weight_kg": float(payload.weight_kg),
            "dimensions": payload.dimensions or "20x15x10 cm",
            "cod_amount": float(payload.cod_amount) if not payload.is_prepaid else 0.0,
            "is_prepaid": bool(payload.is_prepaid),
            "estimated_delivery": "Pending Dispatch",
            "created_at": now_iso,
            "special_instructions": payload.special_instructions,
            "failure_reason": None,
            "courier_name": None,
            "courier_phone": None,
        }

        if not self.repository:
            _MOCK_ORDERS.insert(0, order_dict)

        logger.info("New merchant order created: %s (%s)", tracking_number, payload.recipient_name)
        return MerchantOrderResponse(**order_dict)

    async def update_order_status(
        self,
        order_id_or_tracking: str,
        payload: MerchantOrderStatusUpdate,
        owner: Optional[int] = None,
    ) -> Optional[MerchantOrderResponse]:
        """Update a local demo order. Persisted parcel status belongs to delivery operations."""
        q = order_id_or_tracking.strip().lower()
        if self.repository:
            return None
        target: Optional[Dict[str, Any]] = None
        for o in _MOCK_ORDERS:
            if owner is not None and o.get("merchant_id") != owner:
                continue
            if o["id"].lower() == q or o["tracking_number"].lower() == q:
                target = o
                break

        if not target:
            return None

        target["status"] = payload.status
        if payload.failure_reason:
            target["failure_reason"] = payload.failure_reason
        if payload.courier_name:
            target["courier_name"] = payload.courier_name
        if payload.courier_phone:
            target["courier_phone"] = payload.courier_phone

        return MerchantOrderResponse(**target)

    # ------------------------------------------------------------------
    # KPIs & Summary
    # ------------------------------------------------------------------

    async def get_kpis(self, merchant_id: str = "me") -> MerchantKpisResponse:
        """Calculate live KPIs across all orders."""
        orders_resp = await self.get_orders(merchant_id=merchant_id, limit=500)
        total_orders = len(orders_resp)
        in_transit = sum(1 for o in orders_resp if o.status == "in_transit")
        out_for_delivery = sum(1 for o in orders_resp if o.status == "out_for_delivery")
        delivered = sum(1 for o in orders_resp if o.status == "delivered")
        failed = sum(1 for o in orders_resp if o.status in ("failed", "cancelled"))
        pending_cod = sum(
            o.cod_amount for o in orders_resp
            if o.status not in ("failed", "cancelled") and not o.is_prepaid
        )
        completed = delivered + failed
        success_rate = round((delivered / completed) * 100) if completed > 0 else 100

        return MerchantKpisResponse(
            total_orders=total_orders,
            in_transit=in_transit,
            out_for_delivery=out_for_delivery,
            delivered=delivered,
            failed=failed,
            pending_cod=float(pending_cod),
            success_rate=success_rate,
        )

    async def get_dashboard_summary(self, merchant_id: str = "me") -> MerchantDashboardSummaryResponse:
        """Get full dashboard bundle: KPIs, recent orders, credentials, webhooks."""
        merchant = await self.get_merchant_by_identifier(merchant_id)
        kpis = await self.get_kpis(merchant_id)
        orders_resp = await self.get_orders(merchant_id=merchant_id, limit=6)
        recent_orders = orders_resp
        credentials = await self.get_credentials(merchant_id)
        config = None
        if self.repository and self.repository.session and merchant:
            config = await webhooks.get_config(self.repository.session, merchant["id"])
        webhook_config = WebhookConfigResponse(**webhooks.config_view(config))

        m_code = merchant.get("merchant_code", "") if merchant else ""
        b_name = merchant.get("business_name", "") if merchant else ""

        return MerchantDashboardSummaryResponse(
            merchant_id=m_code,
            business_name=b_name,
            kpis=kpis,
            recent_orders=recent_orders,
            credentials=credentials,
            webhook_config=webhook_config,
        )

    # ------------------------------------------------------------------
    # API Credentials & Key Management
    # ------------------------------------------------------------------

    async def get_credentials(self, merchant_id: str = "me") -> ApiCredentialsResponse:
        if self.repository:
            record = await self._locked_credentials(merchant_id)
            self._ensure_credentials(record)
            await self.repository.session.flush()
            merchant = self._format_merchant_dict(record)
        else:
            merchant = await self.get_merchant_by_identifier(merchant_id)
        if not merchant:
            return ApiCredentialsResponse(
                merchant_id="",
                business_name="",
                live_key="",
                test_key="",
                client_id="",
                client_secret="",
                rate_limit_per_day=10000,
                used_today=0,
            )
        return ApiCredentialsResponse(
            merchant_id=merchant.get("merchant_code", f"MER-{merchant.get('id', 1):06d}"),
            business_name=merchant.get("business_name", ""),
            live_key=merchant.get("live_key", f"nd_live_{secrets.token_hex(16)}"),
            test_key=merchant.get("test_key", f"nd_test_{secrets.token_hex(16)}"),
            client_id=merchant.get("client_id", f"nexdrop_app_{merchant.get('id', 1)}"),
            client_secret=merchant.get("client_secret", f"sec_{secrets.token_hex(16)}"),
            rate_limit_per_day=merchant.get("rate_limit_per_day", 10000),
            used_today=merchant.get("used_today", 0),
        )

    async def _locked_credentials(self, merchant_id: str) -> Merchant:
        record = await self.repository.session.scalar(
            select(Merchant).where(Merchant.id == int(merchant_id))
            .with_for_update().execution_options(populate_existing=True)
        )
        if record is None or record.approval_status != ApprovalStatus.APPROVED:
            raise HTTPException(403, "Approved merchant account required.")
        return record

    async def regenerate_key(self, merchant_id: str = "me", key_type: str = "live") -> ApiCredentialsResponse:
        if key_type not in {"live", "test"}:
            raise HTTPException(422, "Unknown API key type.")
        if self.repository:
            record = await self._locked_credentials(merchant_id)
            token = f"nd_{key_type}_{secrets.token_hex(20)}"
            if key_type == "live":
                record.api_key = token
            else:
                record.test_api_key = token
            await self.repository.session.flush()
            return await self.get_credentials(merchant_id)
        merchant = await self.get_merchant_by_identifier(merchant_id) or _MOCK_MERCHANTS.get(1)
        if not merchant:
            return await self.get_credentials(merchant_id)
        new_token = f"nd_{key_type}_{secrets.token_hex(20)}"
        if key_type == "test":
            merchant["test_key"] = new_token
        else:
            merchant["live_key"] = new_token
        logger.info("API key regenerated for %s: %s", merchant.get("business_name"), key_type)
        return await self.get_credentials(merchant_id)
