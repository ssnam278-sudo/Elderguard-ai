"""Application configuration loaded from environment variables and optional .env file."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def _load_dotenv_file(env_path: Path) -> None:
    """Load key=value pairs from .env without overriding existing environment variables."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _env_str(key: str, default: str) -> str:
    return os.environ.get(key, default)


def _env_int(key: str, default: int) -> int:
    val = os.environ.get(key)
    return int(val) if val not in (None, "") else default


def _env_float(key: str, default: float) -> float:
    val = os.environ.get(key)
    return float(val) if val not in (None, "") else default


def _env_bool(key: str, default: bool) -> bool:
    val = os.environ.get(key)
    if val is None or val == "":
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


class Settings(BaseModel):
    """Typed configuration for ELDERGUARD AI backend."""

    # Server & Security
    app_env: str = Field(default="development")
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000)
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")
    elderguard_api_key: str = Field(default="")

    # Camera & Video
    camera_index: int = Field(default=0)
    frame_width: int = Field(default=640, ge=320, le=1920)
    frame_height: int = Field(default=480, ge=240, le=1080)
    target_fps: int = Field(default=15, ge=5, le=60)
    demo_mode_auto_fallback: bool = Field(default=True)
    force_demo_mode: bool = Field(default=False)

    # Model & Tracking
    yolo_model_path: str = Field(default="yolo11n-pose.pt")
    yolo_confidence: float = Field(default=0.45, ge=0.1, le=0.95)
    yolo_config_dir: str = Field(default=str(BASE_DIR / ".yolo_config"))

    # Temporal Safety Thresholds
    fall_torso_angle_deg: float = Field(default=52.0, ge=25.0, le=85.0)
    fall_drop_velocity_norm: float = Field(default=0.38, ge=0.1, le=2.0)
    fall_immobility_sec: float = Field(default=2.5, ge=0.5, le=30.0)
    inactivity_threshold_sec: float = Field(default=30.0, ge=5.0, le=3600.0)
    sos_hold_frames: int = Field(default=6, ge=2, le=60)
    wandering_distance_norm: float = Field(default=2.5, ge=0.5, le=20.0)
    alert_cooldown_sec: float = Field(default=15.0, ge=2.0, le=300.0)

    # Privacy & Storage
    database_path: str = Field(default=str(BASE_DIR / "data" / "elderguard.db"))
    snapshot_dir: str = Field(default=str(BASE_DIR / "data" / "snapshots"))
    allow_snapshot_capture: bool = Field(default=False)

    # Video Intelligence Module
    upload_dir: str = Field(default=str(BASE_DIR / "data" / "uploads"))
    max_upload_mb: int = Field(default=200, ge=1, le=2048)
    max_video_duration_sec: int = Field(default=1800, ge=10, le=7200)
    video_sample_fps: float = Field(default=30.0, ge=1.0, le=60.0)
    video_analysis_width: int = Field(default=640, ge=320, le=1280)
    delete_upload_after_processing: bool = Field(default=False)

    # Telegram
    telegram_enabled: bool = Field(default=False)
    telegram_bot_token: str = Field(default="")
    telegram_chat_id: str = Field(default="")

    @classmethod
    def from_env(cls) -> "Settings":
        _load_dotenv_file(BASE_DIR / ".env")
        return cls(
            app_env=_env_str("APP_ENV", "development"),
            host=_env_str("HOST", "0.0.0.0"),
            port=_env_int("PORT", 8000),
            cors_origins=_env_str("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"),
            elderguard_api_key=_env_str("ELDERGUARD_API_KEY", ""),
            camera_index=_env_int("CAMERA_INDEX", 0),
            frame_width=_env_int("FRAME_WIDTH", 640),
            frame_height=_env_int("FRAME_HEIGHT", 480),
            target_fps=_env_int("TARGET_FPS", 15),
            demo_mode_auto_fallback=_env_bool("DEMO_MODE_AUTO_FALLBACK", True),
            force_demo_mode=_env_bool("FORCE_DEMO_MODE", False),
            yolo_model_path=_env_str("YOLO_MODEL_PATH", "yolo11n-pose.pt"),
            yolo_confidence=_env_float("YOLO_CONFIDENCE", 0.45),
            yolo_config_dir=_env_str("YOLO_CONFIG_DIR", str(BASE_DIR / ".yolo_config")),
            fall_torso_angle_deg=_env_float("FALL_TORSO_ANGLE_DEG", 52.0),
            fall_drop_velocity_norm=_env_float("FALL_DROP_VELOCITY_NORM", 0.38),
            fall_immobility_sec=_env_float("FALL_IMMOBILITY_SEC", 2.5),
            inactivity_threshold_sec=_env_float("INACTIVITY_THRESHOLD_SEC", 30.0),
            sos_hold_frames=_env_int("SOS_HOLD_FRAMES", 6),
            wandering_distance_norm=_env_float("WANDERING_DISTANCE_NORM", 2.5),
            alert_cooldown_sec=_env_float("ALERT_COOLDOWN_SEC", 15.0),
            database_path=_env_str("DATABASE_PATH", str(BASE_DIR / "data" / "elderguard.db")),
            snapshot_dir=_env_str("SNAPSHOT_DIR", str(BASE_DIR / "data" / "snapshots")),
            allow_snapshot_capture=_env_bool("ALLOW_SNAPSHOT_CAPTURE", False),
            upload_dir=_env_str("UPLOAD_DIR", str(BASE_DIR / "data" / "uploads")),
            max_upload_mb=_env_int("MAX_UPLOAD_MB", 200),
            max_video_duration_sec=_env_int("MAX_VIDEO_DURATION_SEC", 1800),
            video_sample_fps=_env_float("VIDEO_SAMPLE_FPS", 4.0),
            video_analysis_width=_env_int("VIDEO_ANALYSIS_WIDTH", 640),
            delete_upload_after_processing=_env_bool("DELETE_UPLOAD_AFTER_PROCESSING", False),
            telegram_enabled=_env_bool("TELEGRAM_ENABLED", False),
            telegram_bot_token=_env_str("TELEGRAM_BOT_TOKEN", ""),
            telegram_chat_id=_env_str("TELEGRAM_CHAT_ID", ""),
        )

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def ensure_directories(self) -> None:
        """Create required writable directories and configure Ultralytics config dir."""
        os.environ["YOLO_CONFIG_DIR"] = self.yolo_config_dir
        Path(self.yolo_config_dir).mkdir(parents=True, exist_ok=True)
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.upload_dir).mkdir(parents=True, exist_ok=True)
        if self.allow_snapshot_capture:
            Path(self.snapshot_dir).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings.from_env()
    settings.ensure_directories()
    return settings
