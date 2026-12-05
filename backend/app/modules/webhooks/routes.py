import json
import os
import secrets

from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.auth.dependencies import get_authenticated_merchant_profile
from app.modules.webhooks import service
from app.modules.webhooks.schemas import (
    WebhookConfigSchema, WebhookLogResponse, WebhookTestPingRequest, WebhookTestPingResponse,
)

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


def owned_merchant_id(merchant_id: str, merchant=Depends(get_authenticated_merchant_profile)) -> int:
    if merchant_id not in {"me", str(merchant.id), f"MER-{merchant.id:06d}"}:
        raise HTTPException(403, "This merchant account is outside your session.")
    return merchant.id


@router.get("/merchant/{merchant_id}/config", response_model=WebhookConfigSchema)
async def config(owner: int = Depends(owned_merchant_id), session: AsyncSession = Depends(get_db)):
    return service.config_view(await service.get_config(session, owner))


@router.post("/merchant/{merchant_id}/config", response_model=WebhookConfigSchema)
async def save(payload: WebhookConfigSchema, owner: int = Depends(owned_merchant_id),
               session: AsyncSession = Depends(get_db)):
    changes = payload.model_dump(exclude_unset=True)
    return service.config_view(await service.save_config(session, owner, changes))


@router.get("/merchant/{merchant_id}/logs", response_model=list[WebhookLogResponse])
async def logs(owner: int = Depends(owned_merchant_id), session: AsyncSession = Depends(get_db)):
    return await service.recent_logs(session, owner, 50)


@router.post("/test-ping", response_model=WebhookTestPingResponse)
async def ping(payload: WebhookTestPingRequest, merchant=Depends(get_authenticated_merchant_profile),
               session: AsyncSession = Depends(get_db)):
    config = await service.get_config(session, merchant.id)
    if not config or config.target_url != payload.target_url:
        raise HTTPException(409, "Save this webhook endpoint before testing it.")
    row = await service.test_delivery(session, merchant.id, payload.event, payload.tracking_number)
    return dict(success=row.delivery_status == "delivered", status_code=row.status_code,
                status_text=row.status_text, duration_ms=row.duration_ms,
                payload_sent=json.loads(row.payload_summary), message=row.status_text,
                signature=(service.compute_hmac_signature(service.signing_secret(config),
                          row.payload_summary.encode()) if row.status_text != "Signing secret unavailable" else ""))


@router.post("/internal/process-due", include_in_schema=False)
async def process_due(authorization: str = Header(default="")):
    expected = os.getenv("WEBHOOK_PROCESSOR_TOKEN", "")
    if not expected or not secrets.compare_digest(authorization.encode(), ("Bearer " + expected).encode()):
        raise HTTPException(401, "Unauthorized webhook processor.")
    return {"processed": await service.process_due(limit=1)}
