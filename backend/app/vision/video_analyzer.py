"""Batch-sampled YOLO11 Pose + Temporal Activity Video Analyzer."""

from __future__ import annotations

import asyncio
import logging
import math
import uuid
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

import cv2

from ..config import Settings
from ..models.schemas import (
    AlertSeverity,
    EventType,
    PostureLabel,
    RiskLevel,
    RuntimeThresholds,
    SafetyEvent,
    VideoActivityEvent,
    VideoFrameObservation,
    VideoFramePersonOverlay,
    VideoJobInfo,
    VideoJobStatus,
    VideoSummaryReport,
)
from ..notifications.telegram import TelegramNotifier
from ..storage.database import Database
from .pose_detector import PoseDetector, TrackedPerson
from .temporal_analyzer import TemporalSafetyAnalyzer

logger = logging.getLogger("elderguard.video_analyzer")


def format_ts(sec: float) -> str:
    total = max(0, int(round(sec)))
    m, s = divmod(total, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


class VideoAnalysisEngine:
    """Processes uploaded videos in streaming frame batches without loading entire video into RAM."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        notifier: Optional[TelegramNotifier] = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.notifier = notifier

    def analyze_job(
        self,
        job_id: str,
        file_path: str,
        sample_fps: float = 30.0,
        thresholds: Optional[RuntimeThresholds] = None,
        detector_override: Optional[PoseDetector] = None,
        frame_provider: Optional[Callable[[int, float], List[TrackedPerson]]] = None,
    ) -> VideoJobInfo:
        """
        Stream video frames, run YOLO11 Pose + ByteTrack + temporal activity analysis,
        persist events & frame overlays, and build a grounded safety summary.
        """
        loaded = self.db.get_video_job(job_id)
        if not loaded:
            raise ValueError(f"Video job {job_id} not found")
        job, _ = loaded

        job.status = VideoJobStatus.PROCESSING
        job.progress_pct = 0.0
        job.error_message = None
        self.db.save_video_job(job, file_path)

        try:
            cap = cv2.VideoCapture(file_path)
            if not cap.isOpened():
                raise RuntimeError("Could not open uploaded video file.")

            native_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            stride = max(1, int(round(native_fps / max(sample_fps, 0.5))))
            est_sampled = max(1, total_frames // stride) if total_frames > 0 else 1
            job.sampled_frames = est_sampled
            self.db.save_video_job(job, file_path)

            detector = detector_override or PoseDetector(
                model_path=self.settings.yolo_model_path,
                confidence=min(self.settings.yolo_confidence, 0.25),
                yolo_config_dir=self.settings.yolo_config_dir,
                imgsz=640,
                use_bytetrack=False,
            )
            if frame_provider is None and not detector.model_loaded:
                detector.load()

            active_thresholds = thresholds or RuntimeThresholds(
                fall_torso_angle_deg=self.settings.fall_torso_angle_deg,
                fall_drop_velocity_norm=self.settings.fall_drop_velocity_norm,
                fall_immobility_sec=self.settings.fall_immobility_sec,
                inactivity_threshold_sec=self.settings.inactivity_threshold_sec,
                sos_hold_frames=self.settings.sos_hold_frames,
                wandering_distance_norm=self.settings.wandering_distance_norm,
                alert_cooldown_sec=self.settings.alert_cooldown_sec,
            )
            analyzer = TemporalSafetyAnalyzer(active_thresholds)

            events: List[VideoActivityEvent] = []
            observations: List[VideoFrameObservation] = []

            # Per-person activity state tracking
            seen_persons: set[int] = set()
            last_seen_ts: Dict[int, float] = {}
            last_activity: Dict[int, str] = {}
            was_down: Dict[int, bool] = {}
            inactivity_start: Dict[int, Optional[float]] = {}
            inactivity_periods: List[Dict[str, float]] = []
            prev_center: Dict[int, tuple[float, float]] = {}

            frame_idx = 0
            processed = 0

            while True:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break

                if frame_idx % stride == 0:
                    ts_sec = round(frame_idx / max(native_fps, 1.0), 2)
                    h, w = frame.shape[:2]
                    target_w = min(self.settings.video_analysis_width, w)
                    scale = target_w / max(w, 1)
                    target_h = max(1, int(round(h * scale)))
                    resized = cv2.resize(frame, (target_w, target_h)) if scale < 1.0 else frame

                    if frame_provider is not None:
                        persons = frame_provider(frame_idx, ts_sec)
                    else:
                        persons = detector.detect_and_track(resized)

                    telemetry_list, safety_events = analyzer.process_frame(
                        persons, target_w, target_h, [], timestamp=ts_sec
                    )

                    # Record overlays for Interactive Video Player
                    overlays: List[VideoFramePersonOverlay] = []
                    for p, tel in zip(persons, telemetry_list):
                        kpts_norm = [
                            [
                                round(float(p.keypoints[k, 0]) / max(target_w, 1), 4),
                                round(float(p.keypoints[k, 1]) / max(target_h, 1), 4),
                                round(float(p.keypoints[k, 2]), 2),
                            ]
                            for k in range(17)
                        ]
                        overlays.append(
                            VideoFramePersonOverlay(
                                person_id=p.person_id,
                                bbox_norm=list(tel.bbox_norm),
                                posture=tel.posture.value,
                                fall_risk_score=tel.fall_risk_score,
                                keypoints_norm=kpts_norm,
                            )
                        )
                    observations.append(VideoFrameObservation(timestamp_sec=ts_sec, persons=overlays))

                    # Emit entry / activity / transition events
                    active_ids = set()
                    for tel in telemetry_list:
                        pid = tel.person_id
                        active_ids.add(pid)
                        last_seen_ts[pid] = ts_sec

                        if pid not in seen_persons:
                            seen_persons.add(pid)
                            events.append(
                                VideoActivityEvent(
                                    id=f"vevt-{uuid.uuid4().hex[:10]}",
                                    job_id=job_id,
                                    timestamp_sec=ts_sec,
                                    activity="person_detected",
                                    category="presence",
                                    confidence=0.92,
                                    risk_level=RiskLevel.LOW,
                                    person_id=pid,
                                    description=f"Person #{pid} entered camera view.",
                                )
                            )

                        # Determine high-level activity
                        cx = (tel.bbox_norm[0] + tel.bbox_norm[2]) * 0.5
                        cy = (tel.bbox_norm[1] + tel.bbox_norm[3]) * 0.5
                        disp = 0.0
                        if pid in prev_center:
                            disp = math.hypot(cx - prev_center[pid][0], cy - prev_center[pid][1])
                        prev_center[pid] = (cx, cy)

                        if tel.posture in (PostureLabel.COLLAPSED, PostureLabel.LYING_REST):
                            was_down[pid] = True
                            act = "lying_down" if tel.posture == PostureLabel.LYING_REST else "collapsed"
                        elif was_down.get(pid, False) and tel.posture in (
                            PostureLabel.STANDING,
                            PostureLabel.SITTING,
                        ):
                            was_down[pid] = False
                            act = "getting_up"
                        elif tel.posture == PostureLabel.SITTING:
                            act = "sitting"
                        elif tel.posture == PostureLabel.STANDING and disp > 0.018:
                            act = "walking"
                        elif tel.posture == PostureLabel.HUNCHED:
                            act = "unusual_posture"
                        else:
                            act = "standing"

                        if last_activity.get(pid) != act:
                            last_activity[pid] = act
                            risk = (
                                RiskLevel.HIGH
                                if act == "collapsed"
                                else RiskLevel.MEDIUM
                                if act in ("lying_down", "unusual_posture")
                                else RiskLevel.LOW
                            )
                            label_map = {
                                "walking": f"Person #{pid} walking.",
                                "sitting": f"Person #{pid} sitting.",
                                "standing": f"Person #{pid} standing.",
                                "lying_down": f"Person #{pid} lying down.",
                                "collapsed": f"Person #{pid} in collapsed horizontal posture.",
                                "getting_up": f"Person #{pid} getting up from horizontal posture.",
                                "unusual_posture": f"Person #{pid} showing hunched/unusual posture.",
                            }
                            events.append(
                                VideoActivityEvent(
                                    id=f"vevt-{uuid.uuid4().hex[:10]}",
                                    job_id=job_id,
                                    timestamp_sec=ts_sec,
                                    activity=act,
                                    category="activity",
                                    confidence=0.86,
                                    risk_level=risk,
                                    person_id=pid,
                                    description=label_map.get(act, f"Person #{pid}: {act}."),
                                )
                            )

                        # Track inactivity spans
                        if tel.motion_energy < 0.012:
                            if inactivity_start.get(pid) is None:
                                inactivity_start[pid] = ts_sec
                        else:
                            start_t = inactivity_start.get(pid)
                            if start_t is not None and (ts_sec - start_t) >= 4.0:
                                inactivity_periods.append(
                                    {
                                        "person_id": float(pid),
                                        "start_sec": round(start_t, 1),
                                        "end_sec": round(ts_sec, 1),
                                        "duration_sec": round(ts_sec - start_t, 1),
                                    }
                                )
                            inactivity_start[pid] = None

                    # Detect persons leaving view (> 2.0s absence)
                    for pid in list(last_seen_ts.keys()):
                        if pid not in active_ids and (ts_sec - last_seen_ts[pid]) >= 2.0:
                            events.append(
                                VideoActivityEvent(
                                    id=f"vevt-{uuid.uuid4().hex[:10]}",
                                    job_id=job_id,
                                    timestamp_sec=ts_sec,
                                    activity="left_view",
                                    category="presence",
                                    confidence=0.85,
                                    risk_level=RiskLevel.LOW,
                                    person_id=pid,
                                    description=f"Person #{pid} left camera view.",
                                )
                            )
                            del last_seen_ts[pid]
                            last_activity.pop(pid, None)

                    # Convert TemporalSafetyAnalyzer safety events
                    for se in safety_events:
                        risk = (
                            RiskLevel.CRITICAL
                            if se.severity.value == "critical"
                            else RiskLevel.MEDIUM
                            if se.severity.value == "warning"
                            else RiskLevel.LOW
                        )
                        act_name = (
                            "possible_fall"
                            if se.event_type == EventType.POSSIBLE_FALL
                            else se.event_type.value
                        )
                        events.append(
                            VideoActivityEvent(
                                id=f"vevt-{uuid.uuid4().hex[:10]}",
                                job_id=job_id,
                                timestamp_sec=ts_sec,
                                activity=act_name,
                                category="safety_alert",
                                confidence=se.confidence,
                                risk_level=risk,
                                person_id=se.person_id,
                                description=se.description,
                            )
                        )

                    processed += 1
                    if processed % 10 == 0:
                        job.processed_frames = processed
                        job.progress_pct = round(min(98.0, (processed / max(est_sampled, 1)) * 100.0), 1)
                        self.db.save_video_job(job, file_path)

                frame_idx += 1

            cap.release()

            # Close any open inactivity period at end of video
            end_ts = round(frame_idx / max(native_fps, 1.0), 2)
            for pid, start_t in inactivity_start.items():
                if start_t is not None and (end_ts - start_t) >= 4.0:
                    inactivity_periods.append(
                        {
                            "person_id": float(pid),
                            "start_sec": round(start_t, 1),
                            "end_sec": round(end_ts, 1),
                            "duration_sec": round(end_ts - start_t, 1),
                        }
                    )

            events.sort(key=lambda e: e.timestamp_sec)
            summary = self._build_summary(job, events, inactivity_periods, len(seen_persons))

            job.processed_frames = processed
            job.sampled_frames = processed
            job.progress_pct = 100.0
            job.status = VideoJobStatus.COMPLETED
            job.completed_at = datetime.now(timezone.utc)
            job.events = events
            job.summary = summary

            self.db.replace_video_events(job_id, events)
            self.db.replace_video_observations(job_id, observations)
            self.db.save_video_job(job, file_path)
            logger.info("Completed video job %s: %d events, %d observations", job_id, len(events), len(observations))

            # Dispatch Telegram alerts for detected falls / collapses / SOS in uploaded videos
            if self.notifier and self.notifier.is_configured:
                self._notify_telegram_for_video(job, events)

            return job
        except Exception as exc:
            logger.exception("Video analysis failed for %s: %s", job_id, exc)
            job.status = VideoJobStatus.FAILED
            job.error_message = str(exc)
            self.db.save_video_job(job, file_path)
            return job

    def _notify_telegram_for_video(
        self, job: VideoJobInfo, events: List[VideoActivityEvent]
    ) -> None:
        """Send Telegram notifications for critical/collapse events detected in an uploaded video."""
        assert self.notifier is not None
        alert_events = [
            e for e in events if e.activity in ("possible_fall", "sos_gesture")
        ]
        if not alert_events:
            alert_events = [e for e in events if e.activity == "collapsed"]

        for ev in alert_events[:3]:
            evt_type = (
                EventType.SOS_GESTURE
                if ev.activity == "sos_gesture"
                else EventType.POSSIBLE_FALL
            )
            severity = (
                AlertSeverity.CRITICAL
                if ev.risk_level == RiskLevel.CRITICAL
                else AlertSeverity.WARNING
            )
            safety_evt = SafetyEvent(
                id=ev.id,
                event_type=evt_type,
                severity=severity,
                person_id=ev.person_id,
                confidence=ev.confidence,
                title=f"Video Alert: {ev.activity.replace('_', ' ').title()}",
                description=(
                    f"File: {job.filename} | Timestamp: {format_ts(ev.timestamp_sec)} — {ev.description}"
                ),
            )
            try:
                asyncio.run(self.notifier.send_alert(safety_evt))
            except Exception as exc:
                logger.warning("Telegram video notification failed: %s", exc)

    @staticmethod
    def _build_summary(
        job: VideoJobInfo,
        events: List[VideoActivityEvent],
        inactivity_periods: List[Dict[str, float]],
        person_count: int,
    ) -> VideoSummaryReport:
        breakdown: Dict[str, int] = {}
        for ev in events:
            breakdown[ev.activity] = breakdown.get(ev.activity, 0) + 1

        fall_ts = [ev.timestamp_sec for ev in events if ev.activity == "possible_fall"]
        important = [
            f"{format_ts(ev.timestamp_sec)} — {ev.description}"
            for ev in events
            if ev.risk_level in (RiskLevel.CRITICAL, RiskLevel.HIGH, RiskLevel.MEDIUM)
            or ev.activity in ("person_detected", "getting_up", "sitting", "lying_down")
        ][:10]

        safety_concerns: List[str] = []
        if fall_ts:
            ts_str = ", ".join(format_ts(t) for t in fall_ts)
            safety_concerns.append(f"Possible fall event(s) detected at {ts_str}.")
        if any(p["duration_sec"] >= 10.0 for p in inactivity_periods):
            longest = max(p["duration_sec"] for p in inactivity_periods)
            safety_concerns.append(f"Extended inactivity period observed (longest {longest:.1f}s).")
        if breakdown.get("sos_gesture", 0) > 0:
            safety_concerns.append("SOS raised-hand gesture detected.")

        observed_facts = [
            f"Video duration: {format_ts(job.duration_sec)} ({job.width}x{job.height} at {job.fps:.1f} FPS).",
            f"Tracked {person_count} unique person(s) across {job.processed_frames} sampled frames.",
        ]
        if events:
            observed_facts.append(f"Recorded {len(events)} chronological activity/safety events.")
        else:
            observed_facts.append("No human pose detections exceeded confidence thresholds.")

        uncertain_interpretations = [
            "Automated pose & temporal heuristics indicate possible emergencies, not medical certainty.",
            "Occlusion, camera angle, or lighting can affect keypoint accuracy; caregiver review is required.",
        ]

        recommendations = [
            "Review any flagged high/critical timestamps directly in the interactive video player.",
            "Verify whether horizontal postures represent intentional rest vs. an unassisted fall.",
        ]
        if not safety_concerns:
            recommendations.append("No critical safety alerts were triggered; routine check-in is sufficient.")

        overall = (
            f"Analyzed {format_ts(job.duration_sec)} of video with {person_count} tracked person(s). "
            + (
                f"Detected {len(fall_ts)} possible fall event(s) requiring caregiver verification."
                if fall_ts
                else "No falls were detected; see chronological timeline for observed activities."
            )
        )

        return VideoSummaryReport(
            overall_summary=overall,
            activity_breakdown=breakdown,
            important_events=important,
            safety_concerns=safety_concerns,
            possible_fall_timestamps=fall_ts,
            inactivity_periods=inactivity_periods,
            recommendations=recommendations,
            observed_facts=observed_facts,
            uncertain_interpretations=uncertain_interpretations,
        )
