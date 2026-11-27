"""SQLite persistence for events, restricted zones, and runtime settings."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from ..models.schemas import (
    AlertSeverity,
    EventType,
    RestrictedZone,
    RiskLevel,
    RuntimeThresholds,
    SafetyEvent,
    VerificationStatus,
    VideoActivityEvent,
    VideoFrameObservation,
    VideoJobInfo,
    VideoJobStatus,
    VideoSummaryReport,
)


class Database:
    """Thread-safe local SQLite storage with privacy-first minimal retention."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    person_id INTEGER,
                    confidence REAL NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    disclaimer TEXT NOT NULL,
                    verification_status TEXT NOT NULL,
                    verified_by TEXT,
                    verified_at TEXT,
                    snapshot_path TEXT,
                    metadata_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS zones (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    x1 REAL NOT NULL,
                    y1 REAL NOT NULL,
                    x2 REAL NOT NULL,
                    y2 REAL NOT NULL,
                    severity TEXT NOT NULL,
                    enabled INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runtime_settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS video_jobs (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    file_size_bytes INTEGER NOT NULL,
                    duration_sec REAL NOT NULL,
                    fps REAL NOT NULL,
                    width INTEGER NOT NULL,
                    height INTEGER NOT NULL,
                    total_frames INTEGER NOT NULL,
                    sampled_frames INTEGER NOT NULL,
                    processed_frames INTEGER NOT NULL,
                    progress_pct REAL NOT NULL,
                    status TEXT NOT NULL,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    summary_json TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS video_events (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    timestamp_sec REAL NOT NULL,
                    end_timestamp_sec REAL,
                    activity TEXT NOT NULL,
                    category TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    risk_level TEXT NOT NULL,
                    person_id INTEGER,
                    description TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS video_observations (
                    job_id TEXT NOT NULL,
                    timestamp_sec REAL NOT NULL,
                    data_json TEXT NOT NULL
                )
                """
            )
            # Seed a default restricted zone (e.g., Balcony / Stairwell Edge) if empty
            count = conn.execute("SELECT COUNT(*) FROM zones").fetchone()[0]
            if count == 0:
                conn.execute(
                    """
                    INSERT INTO zones (id, name, x1, y1, x2, y2, severity, enabled)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    ("zone-balcony", "Balcony / Stairwell Edge", 0.72, 0.15, 0.97, 0.88, "warning", 1),
                )
            conn.commit()

    def save_event(self, event: SafetyEvent) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO events (
                    id, timestamp, event_type, severity, person_id, confidence,
                    title, description, disclaimer, verification_status,
                    verified_by, verified_at, snapshot_path, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.timestamp.isoformat(),
                    event.event_type.value,
                    event.severity.value,
                    event.person_id,
                    event.confidence,
                    event.title,
                    event.description,
                    event.disclaimer,
                    event.verification_status.value,
                    event.verified_by,
                    event.verified_at.isoformat() if event.verified_at else None,
                    event.snapshot_path,
                    json.dumps(event.metadata),
                ),
            )
            conn.commit()

    def list_events(
        self,
        limit: int = 100,
        severity: Optional[AlertSeverity] = None,
        status: Optional[VerificationStatus] = None,
    ) -> List[SafetyEvent]:
        query = "SELECT * FROM events WHERE 1=1"
        params: list = []
        if severity is not None:
            query += " AND severity = ?"
            params.append(severity.value)
        if status is not None:
            query += " AND verification_status = ?"
            params.append(status.value)
        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        with self._lock, self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_event(r) for r in rows]

    def get_event(self, event_id: str) -> Optional[SafetyEvent]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return self._row_to_event(row) if row else None

    def update_event_verification(
        self,
        event_id: str,
        status: VerificationStatus,
        verified_by: str,
        note: Optional[str] = None,
    ) -> Optional[SafetyEvent]:
        event = self.get_event(event_id)
        if not event:
            return None
        event.verification_status = status
        event.verified_by = verified_by
        event.verified_at = datetime.now(timezone.utc)
        if note:
            event.metadata["verification_note"] = note
        self.save_event(event)
        return event

    def clear_events(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM events")
            conn.commit()
            return cur.rowcount

    def list_zones(self) -> List[RestrictedZone]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM zones ORDER BY name ASC").fetchall()
        return [
            RestrictedZone(
                id=r["id"],
                name=r["name"],
                x1=r["x1"],
                y1=r["y1"],
                x2=r["x2"],
                y2=r["y2"],
                severity=AlertSeverity(r["severity"]),
                enabled=bool(r["enabled"]),
            )
            for r in rows
        ]

    def upsert_zone(self, zone: RestrictedZone) -> RestrictedZone:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO zones (id, name, x1, y1, x2, y2, severity, enabled)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    zone.id,
                    zone.name,
                    zone.x1,
                    zone.y1,
                    zone.x2,
                    zone.y2,
                    zone.severity.value,
                    1 if zone.enabled else 0,
                ),
            )
            conn.commit()
        return zone

    def delete_zone(self, zone_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM zones WHERE id = ?", (zone_id,))
            conn.commit()
            return cur.rowcount > 0

    def load_thresholds(self, default: RuntimeThresholds) -> RuntimeThresholds:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT value_json FROM runtime_settings WHERE key = 'thresholds'"
            ).fetchone()
        if not row:
            return default
        try:
            return RuntimeThresholds.model_validate_json(row["value_json"])
        except Exception:
            return default

    def save_thresholds(self, thresholds: RuntimeThresholds) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runtime_settings (key, value_json) VALUES (?, ?)",
                ("thresholds", thresholds.model_dump_json()),
            )
            conn.commit()

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> SafetyEvent:
        return SafetyEvent(
            id=row["id"],
            timestamp=datetime.fromisoformat(row["timestamp"]),
            event_type=EventType(row["event_type"]),
            severity=AlertSeverity(row["severity"]),
            person_id=row["person_id"],
            confidence=row["confidence"],
            title=row["title"],
            description=row["description"],
            disclaimer=row["disclaimer"],
            verification_status=VerificationStatus(row["verification_status"]),
            verified_by=row["verified_by"],
            verified_at=datetime.fromisoformat(row["verified_at"]) if row["verified_at"] else None,
            snapshot_path=row["snapshot_path"],
            metadata=json.loads(row["metadata_json"]),
        )

    # --- Video Intelligence Storage ---

    def save_video_job(self, job: VideoJobInfo, file_path: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO video_jobs (
                    id, filename, file_path, file_size_bytes, duration_sec, fps,
                    width, height, total_frames, sampled_frames, processed_frames,
                    progress_pct, status, error_message, created_at, completed_at, summary_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.id,
                    job.filename,
                    file_path,
                    job.file_size_bytes,
                    job.duration_sec,
                    job.fps,
                    job.width,
                    job.height,
                    job.total_frames,
                    job.sampled_frames,
                    job.processed_frames,
                    job.progress_pct,
                    job.status.value,
                    job.error_message,
                    job.created_at.isoformat(),
                    job.completed_at.isoformat() if job.completed_at else None,
                    job.summary.model_dump_json() if job.summary else None,
                ),
            )
            conn.commit()

    def get_video_job(self, job_id: str) -> Optional[tuple[VideoJobInfo, str]]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM video_jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            return None
        events = self.list_video_events(job_id)
        return self._row_to_video_job(row, events), row["file_path"]

    def list_video_jobs(self, limit: int = 25) -> List[VideoJobInfo]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM video_jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        out: List[VideoJobInfo] = []
        for r in rows:
            events = self.list_video_events(r["id"])
            out.append(self._row_to_video_job(r, events))
        return out

    def delete_video_job(self, job_id: str) -> Optional[str]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT file_path FROM video_jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                return None
            file_path = row["file_path"]
            conn.execute("DELETE FROM video_events WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM video_observations WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM video_jobs WHERE id = ?", (job_id,))
            conn.commit()
            return file_path

    def replace_video_events(self, job_id: str, events: List[VideoActivityEvent]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM video_events WHERE job_id = ?", (job_id,))
            for ev in events:
                conn.execute(
                    """
                    INSERT INTO video_events (
                        id, job_id, timestamp_sec, end_timestamp_sec, activity,
                        category, confidence, risk_level, person_id, description
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ev.id,
                        job_id,
                        ev.timestamp_sec,
                        ev.end_timestamp_sec,
                        ev.activity,
                        ev.category,
                        ev.confidence,
                        ev.risk_level.value,
                        ev.person_id,
                        ev.description,
                    ),
                )
            conn.commit()

    def list_video_events(self, job_id: str) -> List[VideoActivityEvent]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM video_events WHERE job_id = ? ORDER BY timestamp_sec ASC",
                (job_id,),
            ).fetchall()
        return [
            VideoActivityEvent(
                id=r["id"],
                job_id=r["job_id"],
                timestamp_sec=r["timestamp_sec"],
                end_timestamp_sec=r["end_timestamp_sec"],
                activity=r["activity"],
                category=r["category"],
                confidence=r["confidence"],
                risk_level=RiskLevel(r["risk_level"]),
                person_id=r["person_id"],
                description=r["description"],
            )
            for r in rows
        ]

    def replace_video_observations(
        self, job_id: str, observations: List[VideoFrameObservation]
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM video_observations WHERE job_id = ?", (job_id,))
            conn.executemany(
                "INSERT INTO video_observations (job_id, timestamp_sec, data_json) VALUES (?, ?, ?)",
                [(job_id, obs.timestamp_sec, obs.model_dump_json()) for obs in observations],
            )
            conn.commit()

    def list_video_observations(self, job_id: str) -> List[VideoFrameObservation]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT data_json FROM video_observations WHERE job_id = ? ORDER BY timestamp_sec ASC",
                (job_id,),
            ).fetchall()
        return [VideoFrameObservation.model_validate_json(r["data_json"]) for r in rows]

    @staticmethod
    def _row_to_video_job(
        row: sqlite3.Row, events: List[VideoActivityEvent]
    ) -> VideoJobInfo:
        summary = (
            VideoSummaryReport.model_validate_json(row["summary_json"])
            if row["summary_json"]
            else None
        )
        return VideoJobInfo(
            id=row["id"],
            filename=row["filename"],
            file_size_bytes=row["file_size_bytes"],
            duration_sec=row["duration_sec"],
            fps=row["fps"],
            width=row["width"],
            height=row["height"],
            total_frames=row["total_frames"],
            sampled_frames=row["sampled_frames"],
            processed_frames=row["processed_frames"],
            progress_pct=row["progress_pct"],
            status=VideoJobStatus(row["status"]),
            error_message=row["error_message"],
            created_at=datetime.fromisoformat(row["created_at"]),
            completed_at=datetime.fromisoformat(row["completed_at"]) if row["completed_at"] else None,
            events=events,
            summary=summary,
        )
