from datetime import datetime, timezone

from app.integrations.rabbitmq.client import rabbitmq_client
from app.integrations.websockets.manager import ws_manager


async def publish_parcel_status_event(
    tracking_id: str,
    courier_id: int,
    new_status: str,
    parcel_id: int,
) -> None:
    """Publish parcel.status_changed event to RabbitMQ and broadcast via WebSocket."""
    payload = {
        "tracking_id": tracking_id,
        "parcel_id": parcel_id,
        "courier_id": courier_id,
        "new_status": new_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    # Publish to RabbitMQ (also dispatches to in-process subscribers incl. dispatcher WS)
    await rabbitmq_client.publish_message("parcel.status.changed", payload)
    # Broadcast directly to the courier's personal WebSocket channel
    await ws_manager.broadcast_to_channel(f"courier_{courier_id}", {
        "type": "PARCEL_STATUS_CHANGED",
        "data": payload,
    })


async def notify_courier_assignments(*courier_ids: int) -> None:
    for courier_id in set(courier_ids):
        await ws_manager.broadcast_to_channel(
            f"courier_{courier_id}", {"type": "COURIER_ASSIGNMENTS_CHANGED"}
        )
