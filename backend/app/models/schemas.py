"""Pydantic schemas for ELDERGUARD AI APIs and internal pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional, Tuple

from pydantic import BaseModel, Field


class AlertSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class EventType(str, Enum):
    POSSIBLE_FALL = "possible_fall"
    PROLONGED_INACTIVITY = "prolonged_inactivity"
    UNUSUAL_POSTURE = "unusual_posture"
    SOS_GESTURE = "sos_gesture"
    DANGEROUS_ZONE_ENTRY = "dangerous_zone_entry"
    WANDERING = "wandering"
    CAMERA_HEALTH = "camera_health"


class VerificationStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    FALSE_POSITIVE = "false_positive"
    RESOLVED = "resolved"


class PostureLabel(str, Enum):
    STANDING = "standing"
    SITTING = "sitting"
    LYING_REST = "lying_rest"
    HUNCHED = "hunched"
    COLLAPSED = "collapsed"
    UNKNOWN = "unknown"


class DemoScenario(str, Enum):
    NORMAL_WALK = "normal_walk"
    CALM_LYING = "calm_lying"
    SUDDEN_FALL = "sudden_fall"
    SOS_GESTURE = "sos_gesture"
    ZONE_ENTRY = "zone_entry"
    PROLONGED_INACTIVITY = "prolonged_inactivity"


class RestrictedZone(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=80)
    # Normalized [0..1] coordinates: x1, y1, x2, y2
    x1: float = Field(..., ge=0.0, le=1.0)
    y1: float = Field(..., ge=0.0, le=1.0)
    x2: float = Field(..., ge=0.0, le=1.0)
    y2: float = Field(..., ge=0.0, le=1.0)
    severity: AlertSeverity = AlertSeverity.WARNING
    enabled: bool = True


class ZoneCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    x1: float = Field(..., ge=0.0, le=1.0)
    y1: float = Field(..., ge=0.0, le=1.0)
    x2: float = Field(..., ge=0.0, le=1.0)
    y2: float = Field(..., ge=0.0, le=1.0)
    severity: AlertSeverity = AlertSeverity.WARNING
    enabled: bool = True


class SafetyEvent(BaseModel):
    id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    event_type: EventType
    severity: AlertSeverity
    person_id: Optional[int] = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    title: str
    description: str
    disclaimer: str = (
        "Possible emergency detected by AI. Please verify manually. "
        "Not a medical diagnosis or substitute for emergency services."
    )
    verification_status: VerificationStatus = VerificationStatus.PENDING
    verified_by: Optional[str] = None
    verified_at: Optional[datetime] = None
    snapshot_path: Optional[str] = None
    metadata: Dict[str, float | str | bool] = Field(default_factory=dict)


class EventVerificationRequest(BaseModel):
    status: VerificationStatus
    verified_by: str = Field(default="caregiver", min_length=1, max_length=64)
    note: Optional[str] = Field(default=None, max_length=300)


class RuntimeThresholds(BaseModel):
    fall_torso_angle_deg: float = Field(default=52.0, ge=25.0, le=85.0)
    fall_drop_velocity_norm: float = Field(default=0.38, ge=0.1, le=2.0)
    fall_immobility_sec: float = Field(default=2.5, ge=0.5, le=30.0)
    inactivity_threshold_sec: float = Field(default=30.0, ge=5.0, le=3600.0)
    sos_hold_frames: int = Field(default=6, ge=2, le=60)
    wandering_distance_norm: float = Field(default=2.5, ge=0.5, le=20.0)
    alert_cooldown_sec: float = Field(default=15.0, ge=2.0, le=300.0)
    allow_snapshot_capture: bool = Field(default=False)
    frame_width: int = Field(default=640, ge=320, le=1920)
    frame_height: int = Field(default=480, ge=240, le=1080)
    target_fps: int = Field(default=15, ge=5, le=60)


class PersonTelemetry(BaseModel):
    person_id: int
    posture: PostureLabel
    torso_angle_deg: float
    motion_energy: float
    inactivity_sec: float
    fall_risk_score: float
    sos_frames: int
    in_restricted_zone: Optional[str] = None
    bbox_norm: Tuple[float, float, float, float]


class CameraHealth(BaseModel):
    status: str  # "live" | "demo" | "reconnecting" | "error"
    source: str
    fps: float
    resolution: str
    model_loaded: bool
    model_name: str
    last_frame_at: Optional[datetime] = None
    error_message: Optional[str] = None


class TelemetrySnapshot(BaseModel):
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    camera: CameraHealth
    demo_mode: bool
    demo_scenario: DemoScenario
    persons: List[PersonTelemetry] = Field(default_factory=list)
    active_alerts_count: int = 0
    latest_alert: Optional[SafetyEvent] = None


# --- Video Intelligence Module Schemas ---


class VideoJobStatus(str, Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class VideoActivityEvent(BaseModel):
    id: str
    job_id: str
    timestamp_sec: float = Field(ge=0.0)
    end_timestamp_sec: Optional[float] = None
    activity: str
    category: str
    confidence: float = Field(ge=0.0, le=1.0)
    risk_level: RiskLevel = RiskLevel.LOW
    person_id: Optional[int] = None
    description: str


class VideoFramePersonOverlay(BaseModel):
    person_id: int
    bbox_norm: List[float]  # [x1, y1, x2, y2] in [0..1]
    posture: str
    fall_risk_score: float
    keypoints_norm: List[List[float]]  # 17 x [x_norm, y_norm, conf]


class VideoFrameObservation(BaseModel):
    timestamp_sec: float
    persons: List[VideoFramePersonOverlay] = Field(default_factory=list)
    objects: List[str] = Field(default_factory=list)


class VideoSummaryReport(BaseModel):
    overall_summary: str
    activity_breakdown: Dict[str, int] = Field(default_factory=dict)
    important_events: List[str] = Field(default_factory=list)
    safety_concerns: List[str] = Field(default_factory=list)
    possible_fall_timestamps: List[float] = Field(default_factory=list)
    inactivity_periods: List[Dict[str, float]] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    observed_facts: List[str] = Field(default_factory=list)
    uncertain_interpretations: List[str] = Field(default_factory=list)


class VideoJobInfo(BaseModel):
    id: str
    filename: str
    file_size_bytes: int
    duration_sec: float
    fps: float
    width: int
    height: int
    total_frames: int
    sampled_frames: int = 0
    processed_frames: int = 0
    progress_pct: float = 0.0
    status: VideoJobStatus = VideoJobStatus.QUEUED
    error_message: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    events: List[VideoActivityEvent] = Field(default_factory=list)
    summary: Optional[VideoSummaryReport] = None


class VideoAnalyzeRequest(BaseModel):
    sample_fps: float = Field(default=30.0, ge=1.0, le=60.0)


class TimestampCitation(BaseModel):
    timestamp_sec: float
    label: str
    activity: str
    confidence: float


class VideoAskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=500)


class VideoAskResponse(BaseModel):
    question: str
    answer: str
    citations: List[TimestampCitation] = Field(default_factory=list)
    grounded: bool = True
