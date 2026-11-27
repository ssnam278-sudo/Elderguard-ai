"""Typed FastAPI REST, MJPEG stream, and WebSocket telemetry endpoints."""

from __future__ import annotations

import asyncio
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ..models.schemas import (
    AlertSeverity,
    DemoScenario,
    EventVerificationRequest,
    RestrictedZone,
    RuntimeThresholds,
    SafetyEvent,
    TelemetrySnapshot,
    VerificationStatus,
    ZoneCreateRequest,
)
from ..notifications.telegram import TelegramNotifier
from ..storage.database import Database
from ..vision.video_pipeline import VideoPipeline
from .auth import verify_api_key

router = APIRouter(prefix="/api", tags=["elderguard"])


class DemoToggleRequest(BaseModel):
    enabled: bool
    scenario: Optional[DemoScenario] = None


class CameraToggleRequest(BaseModel):
    enabled: bool


class TelegramConfigRequest(BaseModel):
    enabled: bool = True
    bot_token: Optional[str] = None
    chat_id: str = ""


class StatusResponse(BaseModel):
    ok: bool
    message: str


def _get_pipeline(request: Request) -> VideoPipeline:
    return request.app.state.pipeline


def _get_db(request: Request) -> Database:
    return request.app.state.db


def _get_notifier(request: Request) -> TelegramNotifier:
    return request.app.state.notifier


@router.get("/health", response_model=TelemetrySnapshot)
async def get_health(pipeline: VideoPipeline = Depends(_get_pipeline)) -> TelemetrySnapshot:
    """Return current camera health, active tracked persons, and latest telemetry."""
    return pipeline.get_latest_telemetry()


@router.get("/stream/mjpeg")
async def stream_mjpeg(pipeline: VideoPipeline = Depends(_get_pipeline)) -> StreamingResponse:
    """Live MJPEG video stream with annotated skeleton, bounding boxes, and zones."""

    async def frame_generator():
        last_seq = -1
        while True:
            seq, jpeg = pipeline.get_latest_jpeg_with_seq()
            if jpeg is not None and seq != last_seq:
                last_seq = seq
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
                )
            await asyncio.sleep(0.015)

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@router.get("/events", response_model=List[SafetyEvent])
async def list_events(
    limit: int = Query(default=100, ge=1, le=500),
    severity: Optional[AlertSeverity] = None,
    verification_status: Optional[VerificationStatus] = None,
    db: Database = Depends(_get_db),
) -> List[SafetyEvent]:
    """List recorded safety events ordered newest-first."""
    return db.list_events(limit=limit, severity=severity, status=verification_status)


@router.post("/events/{event_id}/verify", response_model=SafetyEvent, dependencies=[Depends(verify_api_key)])
async def verify_event(
    event_id: str,
    body: EventVerificationRequest,
    db: Database = Depends(_get_db),
) -> SafetyEvent:
    """Manual caregiver verification for an alert (confirmed, false_positive, resolved)."""
    updated = db.update_event_verification(
        event_id=event_id,
        status=body.status,
        verified_by=body.verified_by,
        note=body.note,
    )
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return updated


@router.delete("/events", response_model=StatusResponse, dependencies=[Depends(verify_api_key)])
async def clear_events(db: Database = Depends(_get_db)) -> StatusResponse:
    count = db.clear_events()
    return StatusResponse(ok=True, message=f"Cleared {count} event(s).")


@router.get("/zones", response_model=List[RestrictedZone])
async def list_zones(db: Database = Depends(_get_db)) -> List[RestrictedZone]:
    return db.list_zones()


@router.post("/zones", response_model=RestrictedZone, dependencies=[Depends(verify_api_key)])
async def create_zone(
    body: ZoneCreateRequest,
    db: Database = Depends(_get_db),
) -> RestrictedZone:
    zone = RestrictedZone(
        id=f"zone-{uuid.uuid4().hex[:8]}",
        name=body.name,
        x1=min(body.x1, body.x2),
        y1=min(body.y1, body.y2),
        x2=max(body.x1, body.x2),
        y2=max(body.y1, body.y2),
        severity=body.severity,
        enabled=body.enabled,
    )
    return db.upsert_zone(zone)


@router.put("/zones/{zone_id}", response_model=RestrictedZone, dependencies=[Depends(verify_api_key)])
async def update_zone(
    zone_id: str,
    body: ZoneCreateRequest,
    db: Database = Depends(_get_db),
) -> RestrictedZone:
    zone = RestrictedZone(
        id=zone_id,
        name=body.name,
        x1=min(body.x1, body.x2),
        y1=min(body.y1, body.y2),
        x2=max(body.x1, body.x2),
        y2=max(body.y1, body.y2),
        severity=body.severity,
        enabled=body.enabled,
    )
    return db.upsert_zone(zone)


@router.delete("/zones/{zone_id}", response_model=StatusResponse, dependencies=[Depends(verify_api_key)])
async def delete_zone(zone_id: str, db: Database = Depends(_get_db)) -> StatusResponse:
    deleted = db.delete_zone(zone_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zone not found")
    return StatusResponse(ok=True, message="Zone deleted.")


@router.get("/settings", response_model=RuntimeThresholds)
async def get_thresholds(pipeline: VideoPipeline = Depends(_get_pipeline)) -> RuntimeThresholds:
    return pipeline.thresholds


@router.put("/settings", response_model=RuntimeThresholds, dependencies=[Depends(verify_api_key)])
async def update_thresholds(
    body: RuntimeThresholds,
    pipeline: VideoPipeline = Depends(_get_pipeline),
) -> RuntimeThresholds:
    pipeline.update_thresholds(body)
    return pipeline.thresholds


@router.post("/camera/toggle", response_model=StatusResponse, dependencies=[Depends(verify_api_key)])
async def toggle_camera(
    body: CameraToggleRequest,
    pipeline: VideoPipeline = Depends(_get_pipeline),
) -> StatusResponse:
    pipeline.set_camera_enabled(body.enabled)
    return StatusResponse(
        ok=True,
        message=f"Webcam {'enabled' if body.enabled else 'turned off (privacy standby)'}.",
    )


@router.post("/demo", response_model=StatusResponse, dependencies=[Depends(verify_api_key)])
async def toggle_demo_mode(
    body: DemoToggleRequest,
    pipeline: VideoPipeline = Depends(_get_pipeline),
) -> StatusResponse:
    pipeline.set_demo_mode(body.enabled, body.scenario)
    return StatusResponse(
        ok=True,
        message=f"Demo mode {'enabled' if body.enabled else 'disabled'} ({pipeline.demo.scenario.value}).",
    )


@router.post("/demo/scenario/{scenario}", response_model=StatusResponse, dependencies=[Depends(verify_api_key)])
async def set_demo_scenario(
    scenario: DemoScenario,
    pipeline: VideoPipeline = Depends(_get_pipeline),
) -> StatusResponse:
    pipeline.set_demo_scenario(scenario)
    return StatusResponse(ok=True, message=f"Demo scenario set to {scenario.value}.")


@router.get("/notifications/telegram/status")
async def get_telegram_status(notifier: TelegramNotifier = Depends(_get_notifier)) -> dict:
    return notifier.status_summary()


@router.put("/notifications/telegram/config", response_model=StatusResponse, dependencies=[Depends(verify_api_key)])
async def update_telegram_config(
    body: TelegramConfigRequest,
    notifier: TelegramNotifier = Depends(_get_notifier),
) -> StatusResponse:
    notifier.configure(enabled=body.enabled, bot_token=body.bot_token, chat_id=body.chat_id)
    # Persist to local .env so settings survive restarts (never committed via .gitignore)
    from pathlib import Path
    from ..config import BASE_DIR

    env_path = BASE_DIR / ".env"
    existing: dict[str, str] = {}
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.strip().startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                existing[k.strip()] = v.strip()
    existing["TELEGRAM_ENABLED"] = "true" if notifier.enabled else "false"
    if notifier.bot_token:
        existing["TELEGRAM_BOT_TOKEN"] = notifier.bot_token
    if notifier.chat_id:
        existing["TELEGRAM_CHAT_ID"] = notifier.chat_id
    env_path.write_text("\n".join(f"{k}={v}" for k, v in existing.items()) + "\n", encoding="utf-8")
    return StatusResponse(
        ok=True,
        message=(
            "Telegram alerts enabled and saved."
            if notifier.is_configured
            else "Telegram settings saved (provide Bot Token and Chat ID to enable)."
        ),
    )


@router.post("/notifications/telegram/test", response_model=StatusResponse, dependencies=[Depends(verify_api_key)])
async def test_telegram(notifier: TelegramNotifier = Depends(_get_notifier)) -> StatusResponse:
    ok, msg = await notifier.send_test_message()
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg or "Telegram test failed")
    return StatusResponse(ok=True, message=msg or "Telegram test sent.")


@router.websocket("/ws/telemetry")
async def websocket_telemetry(websocket: WebSocket) -> None:
    await websocket.accept()
    pipeline: VideoPipeline = websocket.app.state.pipeline
    queue = pipeline.subscribe()
    try:
        # Send immediate initial snapshot
        await websocket.send_text(pipeline.get_latest_telemetry().model_dump_json())
        while True:
            snapshot = await queue.get()
            await websocket.send_text(snapshot.model_dump_json())
    except WebSocketDisconnect:
        pass
    finally:
        pipeline.unsubscribe(queue)
