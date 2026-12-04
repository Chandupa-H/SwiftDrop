import secrets
import httpx
from typing import List, Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.core.config import settings
from app.db.session import get_db
from app.modules.merchants.models import Merchant, ApprovalStatus
from app.modules.parcels.models import Parcel, ParcelStatus, DeliveryMethod, CurrentLocationType
from app.modules.merchants.schemas import (
    MerchantApprovalUpdate,
    MerchantRegisterRequest,
    MerchantRegistrationResponse,
    MerchantResponse,
    MerchantStatusResponse,
    MerchantProfileResponse,
    MerchantProfileUpdateRequest,
    MerchantPasswordChangeRequest,
    ApiCredentialsResponse,
    RegenerateKeyRequest,
    OAuthTokenRequest,
    OAuthTokenResponse,
    VerifyKeyRequest,
    VerifyKeyResponse,
    MerchantDeliveryCreate,
    MerchantDeliveryResponse,
    MerchantOrderCreate,
    MerchantOrderResponse,
    MerchantOrderStatusUpdate,
    MerchantKpisResponse,
    WebhookConfigResponse,
    WebhookConfigUpdate,
    WebhookDeliveryLogResponse,
    WebhookTestRequest,
    WebhookTestResponse,
    MerchantDashboardSummaryResponse,
)
from app.modules.merchants.repository import MerchantRepository
from app.modules.merchants.service import MerchantService, merchant_pickup_address
from app.modules.merchants.security import (
    get_authenticated_merchant,
    generate_oauth_token,
    active_merchants,
)
from app.modules.auth.dependencies import get_authenticated_merchant_profile, get_verified_token_claims
from app.modules.admin.auth import require_admin
from app.modules.users.models import User
from app.modules.webhooks import service as webhooks
from app.modules.webhooks.routes import owned_merchant_id

router = APIRouter(prefix="/merchants", tags=["Merchants"])


# ---------------------------------------------------------------------------
# Dependency
# ---------------------------------------------------------------------------

def get_merchant_service(session: AsyncSession = Depends(get_db)) -> MerchantService:
    return MerchantService(MerchantRepository(session))


@router.post(
    "/register",
    response_model=MerchantRegistrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit merchant registration application",
    description=(
        "Creates a new User (role=merchant, inactive) and a Merchant profile "
        "(approval_status=pending). Supported by persistent DB or resilient in-memory mode."
    ),
)
async def register_merchant(
    payload: MerchantRegisterRequest,
    session: AsyncSession = Depends(get_db),
    claims: dict = Depends(get_verified_token_claims),
) -> MerchantRegistrationResponse:
    email = claims["email"].strip().lower()
    if payload.email.strip().lower() != email:
        raise HTTPException(403, "Register with the signed-in account email.")
    payload = payload.model_copy(update={"email": email})
    service = MerchantService(MerchantRepository(session))
    try:
        merchant = await service.register_merchant(payload, session)
        await session.commit()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )
    return MerchantRegistrationResponse(
        merchant_id=merchant["id"] if isinstance(merchant, dict) else merchant.id,
        approval_status=merchant["approval_status"] if isinstance(merchant, dict) else merchant.approval_status,
        message=(
            "Your application has been submitted successfully. "
            "You will be notified once an admin reviews your account."
        ),
    )


@router.get(
    "/me/profile",
    response_model=MerchantProfileResponse,
    summary="Get the authenticated merchant profile",
)
async def get_my_merchant_profile(
    merchant: Merchant = Depends(get_authenticated_merchant_profile),
    session: AsyncSession = Depends(get_db),
) -> MerchantProfileResponse:
    user = await session.get(User, merchant.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Merchant account profile was not found.",
        )
    joined_at = merchant.created_at or user.created_at
    return MerchantProfileResponse(
        id=merchant.id,
        full_name=user.full_name,
        email=user.email,
        contact_phone=user.contact_phone or "",
        business_name=merchant.business_name,
        registration_number=merchant.registration_number,
        business_contact_phone=merchant.contact_phone,
        business_address=merchant.business_address,
        business_type=merchant.business_type,
        website_url=merchant.website_url,
        approval_status=merchant.approval_status,
        rejection_reason=merchant.rejection_reason,
        joined_date=joined_at.date().isoformat(),
    )


@router.patch(
    "/me/profile",
    response_model=MerchantProfileResponse,
    summary="Update the authenticated merchant profile",
)
async def update_my_merchant_profile(
    payload: MerchantProfileUpdateRequest,
    merchant: Merchant = Depends(get_authenticated_merchant_profile),
    session: AsyncSession = Depends(get_db),
) -> MerchantProfileResponse:
    user = await session.get(User, merchant.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Merchant account profile was not found.",
        )

    updates = payload.model_dump(exclude_unset=True)
    if "full_name" in updates:
        user.full_name = updates["full_name"]
    if "contact_phone" in updates:
        user.contact_phone = updates["contact_phone"]
    if "business_name" in updates:
        merchant.business_name = updates["business_name"]
    if "business_contact_phone" in updates:
        merchant.contact_phone = updates["business_contact_phone"]
    if "business_address" in updates:
        merchant.business_address = updates["business_address"]
    if "business_type" in updates:
        merchant.business_type = updates["business_type"]
    if "website_url" in updates:
        merchant.website_url = updates["website_url"]

    await session.commit()
    await session.refresh(user)
    await session.refresh(merchant)
    joined_at = merchant.created_at or user.created_at
    return MerchantProfileResponse(
        id=merchant.id,
        full_name=user.full_name,
        email=user.email,
        contact_phone=user.contact_phone or "",
        business_name=merchant.business_name,
        registration_number=merchant.registration_number,
        business_contact_phone=merchant.contact_phone,
        business_address=merchant.business_address,
        business_type=merchant.business_type,
        website_url=merchant.website_url,
        approval_status=merchant.approval_status,
        rejection_reason=merchant.rejection_reason,
        joined_date=joined_at.date().isoformat(),
    )


@router.post(
    "/me/profile/change-password",
    summary="Change the authenticated merchant's password",
)
async def change_my_merchant_password(
    payload: MerchantPasswordChangeRequest,
    merchant: Merchant = Depends(get_authenticated_merchant_profile),
    session: AsyncSession = Depends(get_db),
) -> None:
    user = await session.get(User, merchant.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Merchant account profile was not found.",
        )
    if not settings.SUPABASE_URL or not settings.SUPABASE_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase authentication is not configured for password changes.",
        )

    auth_url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1"
    headers = {"apikey": settings.SUPABASE_KEY}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            login_response = await client.post(
                f"{auth_url}/token?grant_type=password",
                headers=headers,
                json={"email": user.email, "password": payload.current_password},
            )
            if login_response.status_code in (400, 401):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Current password is incorrect.",
                )
            if login_response.status_code != status.HTTP_200_OK:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Supabase could not verify the current password.",
                )

            try:
                access_token = login_response.json().get("access_token")
            except ValueError as error:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Supabase returned an invalid authentication response.",
                ) from error
            if not isinstance(access_token, str) or not access_token:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Supabase returned an invalid authentication response.",
                )

            update_response = await client.put(
                f"{auth_url}/user",
                headers={**headers, "Authorization": f"Bearer {access_token}"},
                json={"password": payload.new_password},
            )
    except httpx.RequestError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to contact Supabase to change the password.",
        ) from error

    if update_response.status_code not in (200, 201):
        if update_response.status_code in (400, 422):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The new password does not meet Supabase password requirements.",
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase could not update the password.",
        )


# ---------------------------------------------------------------------------
# Authenticated — Status check by JWT (no email lookup needed)
# ---------------------------------------------------------------------------

@router.get(
    "/me/status",
    response_model=MerchantStatusResponse,
    summary="Check own merchant application status (authenticated)",
    description=(
        "Returns the approval status of the authenticated merchant's application "
        "using their Supabase JWT. Works even when is_active=False (pending approval)."
    ),
)
async def get_my_merchant_status(
    claims: dict = Depends(get_verified_token_claims),
    session: AsyncSession = Depends(get_db),
) -> MerchantStatusResponse:
    email = claims.get("email", "").strip().lower()
    if not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unable to determine email from token.",
        )

    merchant = await session.scalar(select(Merchant).join(User, Merchant.user_id == User.id)
                                    .where(func.lower(User.email) == email))
    if not merchant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No merchant application found for the authenticated account.",
        )
    return MerchantStatusResponse(
        merchant_id=merchant.id,
        business_name=merchant.business_name,
        approval_status=merchant.approval_status,
        rejection_reason=merchant.rejection_reason,
    )


# ---------------------------------------------------------------------------
# Public — Application status check
# ---------------------------------------------------------------------------

@router.get(
    "/{merchant_id}/status",
    response_model=MerchantStatusResponse,
    summary="Check merchant application status",
    description="Allows an applicant to check if their registration is approved, pending, or rejected.",
)
async def get_merchant_status(
    merchant_id: str,
    service: MerchantService = Depends(get_merchant_service),
) -> MerchantStatusResponse:
    merchant = await service.get_merchant_by_identifier(merchant_id)
    if not merchant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No merchant application found with ID '{merchant_id}'.",
        )
    return MerchantStatusResponse(
        merchant_id=merchant["id"],
        business_name=merchant["business_name"],
        approval_status=merchant["approval_status"],
        rejection_reason=merchant.get("rejection_reason"),
    )


# ---------------------------------------------------------------------------
# Dashboard — Summary & KPIs
# ---------------------------------------------------------------------------

@router.get(
    "/{merchant_id}/dashboard/summary",
    response_model=MerchantDashboardSummaryResponse,
    summary="Get full merchant dashboard bundle",
    description="Returns KPIs, recent orders, API credentials, and webhook config in a single call.",
)
async def get_dashboard_summary(
    owner: int = Depends(owned_merchant_id),
    service: MerchantService = Depends(get_merchant_service),
) -> MerchantDashboardSummaryResponse:
    return await service.get_dashboard_summary(str(owner))


@router.get(
    "/{merchant_id}/kpis",
    response_model=MerchantKpisResponse,
    summary="Get merchant delivery KPIs",
    description="Calculates total shipments, in-transit, out for delivery, delivered, failed, COD, and success rate.",
)
async def get_merchant_kpis(
    owner: int = Depends(owned_merchant_id),
    service: MerchantService = Depends(get_merchant_service),
) -> MerchantKpisResponse:
    return await service.get_kpis(str(owner))


# ---------------------------------------------------------------------------
# Orders / Shipments Management
# ---------------------------------------------------------------------------

@router.get(
    "/{merchant_id}/orders",
    response_model=List[MerchantOrderResponse],
    summary="List merchant shipment orders",
    description="Returns filtered list of orders by status and search keyword.",
)
async def list_merchant_orders(
    owner: int = Depends(owned_merchant_id),
    status: Optional[str] = Query(default=None, description="Status filter: all, created, in_transit, out_for_delivery, delivered, failed"),
    search: Optional[str] = Query(default=None, description="Search by tracking number, recipient name, city, or phone"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    service: MerchantService = Depends(get_merchant_service),
) -> List[MerchantOrderResponse]:
    return await service.get_orders(
        merchant_id=str(owner),
        status=status,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.post(
    "/{merchant_id}/orders",
    response_model=MerchantOrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new shipment order",
    description="Registers a new parcel delivery order, generates a tracking ID, and triggers webhooks.",
)
async def create_merchant_order(
    payload: MerchantOrderCreate,
    merchant: Merchant = Depends(get_authenticated_merchant_profile),
    owner: int = Depends(owned_merchant_id),
    service: MerchantService = Depends(get_merchant_service),
) -> MerchantOrderResponse:
    return await service.create_order(merchant_id=str(owner), payload=payload, merchant=merchant)


@router.get(
    "/{merchant_id}/orders/{order_id}",
    response_model=MerchantOrderResponse,
    summary="Get single order detail by ID or tracking number",
)
async def get_merchant_order(
    order_id: str,
    owner: int = Depends(owned_merchant_id),
    service: MerchantService = Depends(get_merchant_service),
) -> MerchantOrderResponse:
    order = await service.get_order_by_id_or_tracking(order_id, owner)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with ID or tracking number '{order_id}' not found.",
        )
    return order


@router.patch(
    "/{merchant_id}/orders/{order_id}/status",
    response_model=MerchantOrderResponse,
    summary="Update shipment order status",
)
async def update_merchant_order_status(
    order_id: str,
    payload: MerchantOrderStatusUpdate,
    owner: int = Depends(owned_merchant_id),
    service: MerchantService = Depends(get_merchant_service),
) -> MerchantOrderResponse:
    order = await service.update_order_status(order_id, payload, owner)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with ID or tracking number '{order_id}' not found.",
        )
    return order


# ---------------------------------------------------------------------------
# API Credentials & Key Management
# ---------------------------------------------------------------------------

@router.get(
    "/{merchant_id}/credentials",
    response_model=ApiCredentialsResponse,
    summary="Get merchant API keys and OAuth credentials",
)
async def get_merchant_credentials(
    owner: int = Depends(owned_merchant_id),
    service: MerchantService = Depends(get_merchant_service),
) -> ApiCredentialsResponse:
    return await service.get_credentials(str(owner))


@router.post(
    "/{merchant_id}/credentials/regenerate",
    response_model=ApiCredentialsResponse,
    summary="Regenerate merchant API key",
)
async def regenerate_api_key(
    payload: RegenerateKeyRequest,
    owner: int = Depends(owned_merchant_id),
    service: MerchantService = Depends(get_merchant_service),
) -> ApiCredentialsResponse:
    return await service.regenerate_key(merchant_id=str(owner), key_type=payload.key_type)


# ---------------------------------------------------------------------------
# Developer REST API & OAuth 2.0 Integration
# ---------------------------------------------------------------------------

@router.post(
    "/oauth/token",
    response_model=OAuthTokenResponse,
    summary="OAuth 2.0 client credentials token exchange",
)
async def oauth_token_exchange(
    payload: OAuthTokenRequest,
    session: AsyncSession = Depends(get_db),
) -> OAuthTokenResponse:
    """Exchange Client ID and Client Secret for a scoped Bearer access token."""
    if payload.grant_type != "client_credentials":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported grant_type. Use 'client_credentials'.",
        )

    merchant_id: Optional[int] = None

    stmt = active_merchants().where(
        (Merchant.client_id == payload.client_id) & (Merchant.client_secret == payload.client_secret)
    )
    res = await session.execute(stmt)
    merchant = res.scalar_one_or_none()
    if merchant:
        if merchant.approval_status != ApprovalStatus.APPROVED:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Merchant account is not approved. Cannot issue access token.",
            )
        merchant_id = merchant.id

    if not merchant_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid client_id or client_secret credentials.",
            headers={"WWW-Authenticate": "Basic"},
        )

    token = generate_oauth_token(merchant_id, expires_in_seconds=86400)
    return OAuthTokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=86400,
    )


@router.post(
    "/verify-key",
    response_model=VerifyKeyResponse,
    summary="Verify whether an API key is valid and approved",
)
async def verify_merchant_api_key(
    payload: VerifyKeyRequest,
    session: AsyncSession = Depends(get_db),
) -> VerifyKeyResponse:
    """Test verification tool used in merchant dashboards and API debuggers."""
    key = payload.api_key.strip()
    if not key:
        return VerifyKeyResponse(
            valid=False,
            message="API key cannot be empty.",
        )

    mode = "test" if key.startswith("nd_test_") else "live"

    stmt = active_merchants().where((Merchant.api_key == key) | (Merchant.test_api_key == key))
    res = await session.execute(stmt)
    merchant = res.scalar_one_or_none()
    if merchant:
        is_approved = (merchant.approval_status == ApprovalStatus.APPROVED)
        return VerifyKeyResponse(
            valid=is_approved,
            merchant_id=merchant.id,
            business_name=merchant.business_name,
            approval_status=merchant.approval_status.value,
            key_mode=mode,
            message="Key verified successfully. Authorized for parcel delivery creation."
            if is_approved
            else f"Merchant status is '{merchant.approval_status}'. Access restricted.",
        )

    return VerifyKeyResponse(
        valid=False,
        message="Invalid API key. Check your credentials in the NexDrop Merchant Portal.",
    )


# ---------------------------------------------------------------------------
# Secure Delivery API Endpoints (Secured by API Key / OAuth 2.0)
# ---------------------------------------------------------------------------

@router.post(
    "/deliveries",
    response_model=MerchantDeliveryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new delivery shipment via API (Secured)",
    description=(
        "Authenticated endpoint for merchants to programmatically create delivery orders. "
        "Requires 'X-API-Key' or 'Authorization: Bearer <key_or_token>'. "
        "Automatically fires the 'order.created' webhook notification."
    ),
)
async def create_delivery_via_api(
    payload: MerchantDeliveryCreate,
    merchant: Merchant = Depends(get_authenticated_merchant),
    session: AsyncSession = Depends(get_db),
) -> MerchantDeliveryResponse:
    """Create delivery programmatically, tied to authenticated merchant."""
    tracking_number = f"ND-LK-{secrets.randbelow(900000) + 100000}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    db_parcel = Parcel(
        tracking_number=tracking_number,
        sender_id=merchant.user_id or merchant.id,
        merchant_id=merchant.id,
        recipient_name=payload.recipient_name.strip(),
        recipient_phone=payload.recipient_phone.strip(),
        delivery_address=payload.delivery_address.strip(),
        delivery_city=payload.delivery_city.strip(),
        pickup_address=merchant_pickup_address(merchant),
        weight_kg=float(payload.weight_kg),
        dimensions=payload.dimensions or "20x15x10 cm",
        status=ParcelStatus.PENDING,
        cod_amount=float(payload.cod_amount),
        is_prepaid=payload.cod_amount <= 0.0,
        special_instructions=payload.special_instructions,
        delivery_method=DeliveryMethod.DIRECT,
        current_location_type=CurrentLocationType.SENDER,
    )
    session.add(db_parcel)
    await webhooks.queue_event(session, db_parcel, "order.created")
    await session.commit()

    delivery_record = {
        "tracking_number": tracking_number,
        "sender_id": merchant.id,
        "recipient_name": payload.recipient_name,
        "recipient_phone": payload.recipient_phone,
        "delivery_address": payload.delivery_address,
        "delivery_city": payload.delivery_city,
        "status": "created",
        "weight_kg": payload.weight_kg,
        "cod_amount": payload.cod_amount,
        "special_instructions": payload.special_instructions,
        "created_at": now_str,
    }
    return MerchantDeliveryResponse(**delivery_record)


@router.get(
    "/deliveries",
    response_model=List[MerchantDeliveryResponse],
    summary="List all deliveries for authenticated merchant (Secured)",
)
async def list_merchant_deliveries(
    merchant: Merchant = Depends(get_authenticated_merchant),
    session: AsyncSession = Depends(get_db),
) -> List[MerchantDeliveryResponse]:
    """Return all parcels created by the authenticated merchant."""
    parcels = await session.scalars(select(Parcel).where(
        Parcel.merchant_id == merchant.id
    ).order_by(Parcel.created_at.desc()))
    return [_delivery_response(parcel) for parcel in parcels]


def _delivery_response(parcel: Parcel) -> MerchantDeliveryResponse:
    return MerchantDeliveryResponse(
        tracking_number=parcel.tracking_number,
        status="created" if parcel.status == ParcelStatus.PENDING else parcel.status.value,
        recipient_name=parcel.recipient_name,
        recipient_phone=parcel.recipient_phone,
        delivery_address=parcel.delivery_address,
        delivery_city=parcel.delivery_city,
        weight_kg=parcel.weight_kg,
        cod_amount=parcel.cod_amount or 0,
        special_instructions=parcel.special_instructions,
        created_at=parcel.created_at.strftime("%Y-%m-%d %H:%M:%S"),
    )


@router.get(
    "/deliveries/{tracking_number}",
    response_model=MerchantDeliveryResponse,
    summary="Get delivery status by tracking number (Secured)",
)
async def get_merchant_delivery(
    tracking_number: str,
    merchant: Merchant = Depends(get_authenticated_merchant),
    session: AsyncSession = Depends(get_db),
) -> MerchantDeliveryResponse:
    """Retrieve delivery detail and status for authenticated merchant."""
    parcel = await session.scalar(select(Parcel).where(
        Parcel.merchant_id == merchant.id,
        func.lower(Parcel.tracking_number) == tracking_number.strip().lower(),
    ))
    if parcel is None:
        raise HTTPException(404, "Delivery shipment not found for this merchant.")
    return _delivery_response(parcel)


# ---------------------------------------------------------------------------
# Webhooks Management
# ---------------------------------------------------------------------------

@router.get(
    "/{merchant_id}/webhooks",
    response_model=WebhookConfigResponse,
    summary="Get merchant webhook configuration",
)
async def get_webhook_config(
    owner: int = Depends(owned_merchant_id),
    session: AsyncSession = Depends(get_db),
) -> WebhookConfigResponse:
    return webhooks.config_view(await webhooks.get_config(session, owner))


@router.put(
    "/{merchant_id}/webhooks",
    response_model=WebhookConfigResponse,
    summary="Update merchant webhook configuration",
)
async def update_webhook_config(
    payload: WebhookConfigUpdate,
    owner: int = Depends(owned_merchant_id),
    session: AsyncSession = Depends(get_db),
) -> WebhookConfigResponse:
    config = await webhooks.save_config(session, owner, payload.model_dump(exclude_unset=True))
    return webhooks.config_view(config)


@router.post(
    "/{merchant_id}/webhooks/test",
    response_model=WebhookTestResponse,
    summary="Send test webhook event",
    description="Dispatches a test HMAC-SHA256 signed webhook ping and logs the delivery attempt.",
)
async def test_webhook(
    payload: WebhookTestRequest = WebhookTestRequest(),
    owner: int = Depends(owned_merchant_id),
    session: AsyncSession = Depends(get_db),
) -> WebhookTestResponse:
    row = await webhooks.test_delivery(session, owner, payload.event_type, payload.tracking_number)
    return {"log": webhooks.log_view(row), "message": row.status_text}


@router.get(
    "/{merchant_id}/webhooks/logs",
    response_model=List[WebhookDeliveryLogResponse],
    summary="Get merchant webhook delivery logs",
)
async def get_webhook_logs(
    owner: int = Depends(owned_merchant_id),
    limit: int = Query(default=50, ge=1, le=100),
    session: AsyncSession = Depends(get_db),
) -> List[WebhookDeliveryLogResponse]:
    return await webhooks.recent_logs(session, owner, limit)


# ---------------------------------------------------------------------------
# Admin — Review & Approvals
# ---------------------------------------------------------------------------

@router.get(
    "",
    response_model=List[MerchantResponse],
    dependencies=[Depends(require_admin)],
    summary="List all merchants (admin)",
)
async def list_merchants(
    skip: int = 0,
    limit: int = 50,
    service: MerchantService = Depends(get_merchant_service),
) -> List[MerchantResponse]:
    merchants = await service.list_merchants(skip=skip, limit=limit)
    res = []
    for m in merchants:
        if isinstance(m, dict):
            res.append(MerchantResponse(
                id=m["id"],
                user_id=m["user_id"],
                business_name=m["business_name"],
                registration_number=m["registration_number"],
                contact_phone=m["contact_phone"],
                business_address=m["business_address"],
                business_type=m.get("business_type"),
                website_url=m.get("website_url"),
                approval_status=m["approval_status"],
                rejection_reason=m.get("rejection_reason"),
                api_key=m.get("live_key"),
                created_at=m.get("created_at") or datetime.now(),
                updated_at=m.get("updated_at") or datetime.now(),
            ))
        else:
            res.append(MerchantResponse.model_validate(m))
    return res


@router.get(
    "/pending",
    response_model=List[MerchantResponse],
    dependencies=[Depends(require_admin)],
    summary="List pending merchant applications (admin)",
)
async def list_pending_merchants(
    skip: int = 0,
    limit: int = 50,
    service: MerchantService = Depends(get_merchant_service),
) -> List[MerchantResponse]:
    merchants = await service.get_pending_merchants(skip=skip, limit=limit)
    res = []
    for m in merchants:
        if isinstance(m, dict):
            res.append(MerchantResponse(
                id=m["id"],
                user_id=m["user_id"],
                business_name=m["business_name"],
                registration_number=m["registration_number"],
                contact_phone=m["contact_phone"],
                business_address=m["business_address"],
                business_type=m.get("business_type"),
                website_url=m.get("website_url"),
                approval_status=m["approval_status"],
                rejection_reason=m.get("rejection_reason"),
                api_key=m.get("live_key"),
                created_at=m.get("created_at") or datetime.now(),
                updated_at=m.get("updated_at") or datetime.now(),
            ))
        else:
            res.append(MerchantResponse.model_validate(m))
    return res


@router.get(
    "/{merchant_id}/detail",
    response_model=MerchantResponse,
    dependencies=[Depends(require_admin)],
    summary="Get merchant profile by ID (admin)",
)
async def get_merchant(
    merchant_id: int,
    service: MerchantService = Depends(get_merchant_service),
) -> MerchantResponse:
    merchant = await service.get_merchant(merchant_id)
    if not merchant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Merchant with ID {merchant_id} not found.",
        )
    return MerchantResponse.model_validate(merchant)


@router.patch(
    "/{merchant_id}/approval",
    response_model=MerchantResponse,
    dependencies=[Depends(require_admin)],
    summary="Approve or reject a merchant application (admin)",
)
async def update_merchant_approval(
    merchant_id: int,
    payload: MerchantApprovalUpdate,
    session: AsyncSession = Depends(get_db),
) -> MerchantResponse:
    repo = MerchantRepository(session) if session else None
    service = MerchantService(repo)
    try:
        merchant = await service.approve_merchant(
            merchant_id=merchant_id,
            status=payload.status,
            rejection_reason=payload.rejection_reason,
            session=session,
        )
        await session.commit()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        )
    if isinstance(merchant, dict):
        return MerchantResponse(
            id=merchant["id"],
            user_id=merchant["user_id"],
            business_name=merchant["business_name"],
            registration_number=merchant["registration_number"],
            contact_phone=merchant["contact_phone"],
            business_address=merchant["business_address"],
            business_type=merchant.get("business_type"),
            website_url=merchant.get("website_url"),
            approval_status=merchant["approval_status"],
            rejection_reason=merchant.get("rejection_reason"),
            api_key=merchant.get("live_key"),
            created_at=merchant.get("created_at") or datetime.now(),
            updated_at=merchant.get("updated_at") or datetime.now(),
        )
    return MerchantResponse.model_validate(merchant)
