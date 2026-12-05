import time
import secrets
import logging
from datetime import datetime, timezone
from typing import Optional
from fastapi import Header, HTTPException, status, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_optional_db
from app.modules.users.models import User, UserRole
from app.modules.merchants.models import Merchant, ApprovalStatus

logger = logging.getLogger(__name__)

DAILY_API_RATE_LIMIT = 10000

# In-memory OAuth token cache: token -> (merchant_id, expires_at)
_OAUTH_TOKEN_CACHE: dict[str, tuple[int, float]] = {}


def generate_oauth_token(merchant_id: int, expires_in_seconds: int = 86400) -> str:
    """Generate and store an OAuth 2.0 Bearer token for a merchant."""
    token = f"nd_oauth_{secrets.token_hex(24)}"
    expires_at = time.time() + expires_in_seconds
    _OAUTH_TOKEN_CACHE[token] = (merchant_id, expires_at)
    return token


async def get_authenticated_merchant(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
    session: Optional[AsyncSession] = Depends(get_optional_db),
) -> Merchant:
    """
    Authenticate a merchant using either:
    1. Header `X-API-Key: nd_live_...` or `nd_test_...`
    2. Header `Authorization: Bearer <api_key_or_oauth_token>`

    Validates:
    - Key / token is present.
    - Matches a valid merchant.
    - Merchant account is APPROVED (approval_status == 'approved').
    """
    token_candidate: Optional[str] = None

    if x_api_key:
        token_candidate = x_api_key.strip()
    elif authorization and authorization.startswith("Bearer "):
        token_candidate = authorization.replace("Bearer ", "", 1).strip()
    elif authorization:
        token_candidate = authorization.strip()

    if not token_candidate:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing API authentication credentials. Provide 'X-API-Key' or 'Authorization: Bearer <key>'.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if session is None:
        raise HTTPException(503, "Database connection is required for merchant authentication.")

    # 1. Check if token_candidate is an OAuth token
    if token_candidate in _OAUTH_TOKEN_CACHE:
        merchant_id, expires_at = _OAUTH_TOKEN_CACHE[token_candidate]
        if time.time() > expires_at:
            del _OAUTH_TOKEN_CACHE[token_candidate]
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="OAuth access token has expired. Please request a new token.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        stmt = active_merchants().where(Merchant.id == merchant_id)
    else:
        stmt = active_merchants().where(
            (Merchant.api_key == token_candidate) | (Merchant.test_api_key == token_candidate)
        )
    merchant = await session.scalar(stmt)
    if merchant:
        _validate_merchant_approval(merchant)
        await _record_daily_api_usage(session, merchant)
        return merchant

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid API key or access token. Access denied.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def _record_daily_api_usage(session: AsyncSession, merchant: Merchant) -> None:
    """Enforce and increment the merchant's daily API request counter."""
    today = datetime.now(timezone.utc).date()
    current_count = merchant.api_requests_today if merchant.api_requests_date == today else 0
    if (current_count or 0) >= DAILY_API_RATE_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Daily API rate limit of {DAILY_API_RATE_LIMIT:,} requests exceeded. Quota resets tomorrow (UTC).",
        )
    merchant.api_requests_date = today
    merchant.api_requests_today = (current_count or 0) + 1
    # Commit immediately so read-only GET endpoints persist usage and release SQLite locks before route execution.
    await session.commit()


def _validate_merchant_approval(merchant: Merchant) -> None:
    """Ensure merchant account is approved before granting API delivery access."""
    if merchant.approval_status == ApprovalStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Merchant account is pending admin approval. You cannot access delivery APIs until your business application is approved.",
        )
    if merchant.approval_status == ApprovalStatus.REJECTED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Merchant account was rejected: {merchant.rejection_reason or 'Contact support.'}",
        )


def active_merchants():
    return select(Merchant).join(User, User.id == Merchant.user_id).where(
        User.is_active.is_(True), User.role == UserRole.MERCHANT
    )
