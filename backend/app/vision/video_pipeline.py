"""Asynchronous video capture, pose inference, zone drawing, and MJPEG streaming pipeline."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Coroutine, List, Optional

import cv2
import numpy as np

from ..config import Settings
from ..models.schemas import (
    CameraHealth,
    DemoScenario,
    RestrictedZone,
    RuntimeThresholds,
    SafetyEvent,
    TelemetrySnapshot,
)
from ..notifications.telegram import TelegramNotifier
from ..storage.database import Database
from .demo_simulator import DemoSimulator
from .pose_detector import PoseDetector, TrackedPerson, draw_pose_overlay
from .temporal_analyzer import TemporalSafetyAnalyzer

logger = logging.getLogger("elderguard.pipeline")


class VideoPipeline:
    """Manages webcam or Demo Mode processing loop without blocking FastAPI's event loop."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        notifier: TelegramNotifier,
    ) -> None:
        self.settings = settings
        self.db = db
        self.notifier = notifier

        self.thresholds: RuntimeThresholds = db.load_thresholds(
            RuntimeThresholds(
                fall_torso_angle_deg=settings.fall_torso_angle_deg,
                fall_drop_velocity_norm=settings.fall_drop_velocity_norm,
                fall_immobility_sec=settings.fall_immobility_sec,
                inactivity_threshold_sec=settings.inactivity_threshold_sec,
                sos_hold_frames=settings.sos_hold_frames,
                wandering_distance_norm=settings.wandering_distance_norm,
                alert_cooldown_sec=settings.alert_cooldown_sec,
                allow_snapshot_capture=settings.allow_snapshot_capture,
                frame_width=settings.frame_width,
                frame_height=settings.frame_height,
                target_fps=settings.target_fps,
            )
        )

        self.detector = PoseDetector(
            model_path=settings.yolo_model_path,
            confidence=settings.yolo_confidence,
            yolo_config_dir=settings.yolo_config_dir,
        )
        self.analyzer = TemporalSafetyAnalyzer(self.thresholds)
        self.demo = DemoSimulator()

        self._demo_mode = settings.force_demo_mode
        self._camera_enabled = not settings.force_demo_mode
        self._cap: Optional[cv2.VideoCapture] = None
        self._camera_lock = threading.Lock()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

        self._frame_lock = threading.Lock()
        self._latest_jpeg: Optional[bytes] = None
        self._frame_seq: int = 0
        self._latest_telemetry: Optional[TelemetrySnapshot] = None
        self._subscribers: List[asyncio.Queue[TelemetrySnapshot]] = []

        self._last_persons: List[TrackedPerson] = []
        self._infer_counter: int = 0
        self._fps_measured = 0.0
        self._last_frame_at: Optional[datetime] = None
        self._camera_error: Optional[str] = None
        self._camera_status = "initializing"
        self._last_reconnect_attempt = 0.0

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        if self._running:
            return
        self._loop = loop
        self._running = True
        if not self._demo_mode:
            self.detector.load()
            self._open_camera()
        else:
            self._camera_status = "demo"

        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="video-pipeline")
        self._thread.start()
        logger.info("VideoPipeline started (demo_mode=%s)", self._demo_mode)

    def stop(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        logger.info("VideoPipeline stopped.")

    def _open_camera(self) -> bool:
        try:
            # On Windows, DirectShow (CAP_DSHOW) avoids common MSMF -1072875772 grabFrame failures.
            backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if os.name == "nt" else [cv2.CAP_ANY]
            cap = None
            for backend in backends:
                candidate = cv2.VideoCapture(self.settings.camera_index, backend)
                if not candidate.isOpened():
                    candidate.release()
                    continue
                candidate.set(cv2.CAP_PROP_FRAME_WIDTH, self.thresholds.frame_width)
                candidate.set(cv2.CAP_PROP_FRAME_HEIGHT, self.thresholds.frame_height)
                candidate.set(cv2.CAP_PROP_FPS, max(self.thresholds.target_fps, 25))
                candidate.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                ok, frame = candidate.read()
                if ok and frame is not None:
                    cap = candidate
                    break
                candidate.release()

            if cap is None:
                raise RuntimeError(f"Camera index {self.settings.camera_index} could not grab frames")
            self._cap = cap
            self._camera_status = "live"
            self._camera_error = None
            return True
        except Exception as exc:
            self._cap = None
            self._camera_error = str(exc)
            if self.settings.demo_mode_auto_fallback:
                self._demo_mode = True
                self._camera_status = "demo"
                logger.warning("Webcam unavailable (%s). Switched to Demo Mode.", exc)
            else:
                self._camera_status = "error"
            return False

    def set_camera_enabled(self, enabled: bool) -> None:
        """Explicitly turn the physical webcam ON or OFF (privacy standby)."""
        self._camera_enabled = enabled
        if not enabled:
            self._demo_mode = False
            with self._camera_lock:
                if self._cap is not None:
                    self._cap.release()
                    self._cap = None
            self._camera_status = "off"
            self._camera_error = None
        else:
            self._demo_mode = False
            self._camera_status = "reconnecting"
            self._camera_error = None
            self._last_reconnect_attempt = 0.0

    def set_demo_mode(self, enabled: bool, scenario: Optional[DemoScenario] = None) -> None:
        self._demo_mode = enabled
        if scenario is not None:
            self.demo.set_scenario(scenario)
        if enabled:
            self._camera_enabled = False
            with self._camera_lock:
                if self._cap is not None:
                    self._cap.release()
                    self._cap = None
            self._camera_status = "demo"
            self._camera_error = None
        else:
            self.set_camera_enabled(True)

    def set_demo_scenario(self, scenario: DemoScenario) -> None:
        self._demo_mode = True
        self._camera_status = "demo"
        self.demo.set_scenario(scenario)

    def update_thresholds(self, thresholds: RuntimeThresholds) -> None:
        self.thresholds = thresholds
        self.analyzer.update_thresholds(thresholds)
        self.db.save_thresholds(thresholds)
        if thresholds.allow_snapshot_capture:
            Path(self.settings.snapshot_dir).mkdir(parents=True, exist_ok=True)

    def subscribe(self) -> asyncio.Queue[TelemetrySnapshot]:
        q: asyncio.Queue[TelemetrySnapshot] = asyncio.Queue(maxsize=10)
        self._subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[TelemetrySnapshot]) -> None:
        if q in self._subscribers:
            self._subscribers.remove(q)

    def get_latest_jpeg(self) -> Optional[bytes]:
        with self._frame_lock:
            return self._latest_jpeg

    def get_latest_jpeg_with_seq(self) -> tuple[int, Optional[bytes]]:
        with self._frame_lock:
            return self._frame_seq, self._latest_jpeg

    def get_latest_telemetry(self) -> TelemetrySnapshot:
        with self._frame_lock:
            if self._latest_telemetry is not None:
                return self._latest_telemetry
        return TelemetrySnapshot(
            camera=self._build_camera_health(),
            demo_mode=self._demo_mode,
            demo_scenario=self.demo.scenario,
        )

    def _build_camera_health(self) -> CameraHealth:
        return CameraHealth(
            status=self._camera_status,
            source="Demo Simulator" if self._demo_mode else f"Webcam #{self.settings.camera_index}",
            fps=round(self._fps_measured, 1),
            resolution=f"{self.thresholds.frame_width}x{self.thresholds.frame_height}",
            model_loaded=self.detector.model_loaded,
            model_name=self.settings.yolo_model_path,
            last_frame_at=self._last_frame_at,
            error_message=self._camera_error,
        )

    def _run_loop(self) -> None:
        while self._running:
            t_start = time.perf_counter()
            frame_interval = 1.0 / max(self.thresholds.target_fps, 5)
            w, h = self.thresholds.frame_width, self.thresholds.frame_height

            frame: Optional[np.ndarray] = None
            persons: List[TrackedPerson] = []

            if self._demo_mode:
                frame, persons = self.demo.next_frame(w, h)
                self._camera_status = "demo"
            elif not self._camera_enabled:
                self._camera_status = "off"
                frame = np.zeros((h, w, 3), dtype=np.uint8)
                frame[:, :] = (20, 14, 10)
                cv2.putText(
                    frame,
                    "WEBCAM OFF - PRIVACY STANDBY",
                    (max(20, w // 2 - 175), h // 2),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (180, 190, 205),
                    2,
                    cv2.LINE_AA,
                )
                persons = []
            else:
                if not self.detector.model_loaded:
                    self.detector.load()

                with self._camera_lock:
                    cap_ready = self._cap is not None and self._cap.isOpened()

                if not cap_ready:
                    now_s = time.time()
                    if now_s - self._last_reconnect_attempt > 2.5:
                        self._last_reconnect_attempt = now_s
                        self._camera_status = "reconnecting"
                        with self._camera_lock:
                            self._open_camera()
                    time.sleep(0.2)
                    continue

                with self._camera_lock:
                    if self._cap is None:
                        continue
                    ok, raw = self._cap.read()
                    if not ok or raw is None:
                        self._camera_error = "Camera frame read failed"
                        self._cap.release()
                        self._cap = None
                        if self.settings.demo_mode_auto_fallback:
                            self._demo_mode = True
                            self._camera_enabled = False
                            self._camera_status = "demo"
                        else:
                            self._camera_status = "error"
                        continue

                frame = cv2.resize(raw, (w, h))
                persons = self.detector.detect_and_track(frame)
                self._camera_status = "live"

            zones = self.db.list_zones()
            telemetry_persons, events = self.analyzer.process_frame(persons, w, h, zones)

            postures = {p.person_id: p.posture.value for p in telemetry_persons}
            risks = {p.person_id: p.fall_risk_score for p in telemetry_persons}

            annotated = self._draw_zones(frame, zones)
            annotated = draw_pose_overlay(annotated, persons, postures, risks)

            # Persist and dispatch events
            latest_alert: Optional[SafetyEvent] = None
            for evt in events:
                if self.thresholds.allow_snapshot_capture:
                    snap_path = self._save_snapshot(annotated, evt.id)
                    evt.snapshot_path = snap_path
                self.db.save_event(evt)
                latest_alert = evt
                if self._loop and self.notifier.is_configured:
                    self._dispatch_async(self.notifier.send_alert(evt))

            ok_jpg, buf = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
            self._last_frame_at = datetime.now(timezone.utc)

            pending_count = len(self.db.list_events(limit=100))
            snapshot = TelemetrySnapshot(
                timestamp=self._last_frame_at,
                camera=self._build_camera_health(),
                demo_mode=self._demo_mode,
                demo_scenario=self.demo.scenario,
                persons=telemetry_persons,
                active_alerts_count=pending_count,
                latest_alert=latest_alert,
            )

            with self._frame_lock:
                if ok_jpg:
                    self._latest_jpeg = buf.tobytes()
                    self._frame_seq += 1
                self._latest_telemetry = snapshot

            self._broadcast_telemetry(snapshot)

            elapsed = time.perf_counter() - t_start
            sleep_for = max(0.0, frame_interval - elapsed)
            if sleep_for > 0:
                time.sleep(sleep_for)
            total_dt = max(time.perf_counter() - t_start, 1e-4)
            self._fps_measured = 0.8 * self._fps_measured + 0.2 * (1.0 / total_dt)

    @staticmethod
    def _draw_zones(frame: np.ndarray, zones: List[RestrictedZone]) -> np.ndarray:
        out = frame.copy()
        h, w = out.shape[:2]
        for z in zones:
            if not z.enabled:
                continue
            x1, y1 = int(min(z.x1, z.x2) * w), int(min(z.y1, z.y2) * h)
            x2, y2 = int(max(z.x1, z.x2) * w), int(max(z.y1, z.y2) * h)
            color = (68, 68, 239) if z.severity.value == "critical" else (11, 158, 245)
            overlay = out.copy()
            cv2.rectangle(overlay, (x1, y1), (x2, y2), color, -1)
            cv2.addWeighted(overlay, 0.16, out, 0.84, 0, out)
            cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
            cv2.putText(
                out,
                f"ZONE: {z.name}",
                (x1 + 6, max(18, y1 + 18)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )
        return out

    def _save_snapshot(self, frame: np.ndarray, event_id: str) -> Optional[str]:
        try:
            snap_dir = Path(self.settings.snapshot_dir)
            snap_dir.mkdir(parents=True, exist_ok=True)
            path = snap_dir / f"{event_id}.jpg"
            cv2.imwrite(str(path), frame)
            return str(path)
        except Exception as exc:
            logger.warning("Could not save snapshot: %s", exc)
            return None

    def _dispatch_async(self, coro: Coroutine) -> None:
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, self._loop)

    def _broadcast_telemetry(self, snapshot: TelemetrySnapshot) -> None:
        if not self._loop or not self._loop.is_running():
            return
        for q in list(self._subscribers):
            def _put(queue: asyncio.Queue[TelemetrySnapshot] = q, item: TelemetrySnapshot = snapshot) -> None:
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    queue.put_nowait(item)
                except asyncio.QueueFull:
                    pass

            self._loop.call_soon_threadsafe(_put)
