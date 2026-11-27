"""Multi-frame temporal safety analyzer for fall detection, inactivity, SOS, wandering & zones."""

from __future__ import annotations

import math
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Deque, Dict, List, Optional, Tuple

import numpy as np

from ..models.schemas import (
    AlertSeverity,
    EventType,
    PersonTelemetry,
    PostureLabel,
    RestrictedZone,
    RuntimeThresholds,
    SafetyEvent,
)
from .pose_detector import TrackedPerson


@dataclass
class FrameObservation:
    timestamp: float
    hip_y: float
    head_y: float
    center_x: float
    center_y: float
    torso_angle_deg: float
    aspect_ratio: float
    keypoints: np.ndarray


@dataclass
class PersonState:
    person_id: int
    history: Deque[FrameObservation] = field(default_factory=lambda: deque(maxlen=90))
    estimated_height: float = 200.0
    last_motion_time: float = 0.0
    fall_candidate_since: Optional[float] = None
    hunched_since: Optional[float] = None
    sos_consecutive_frames: int = 0
    cooldowns: Dict[EventType, float] = field(default_factory=dict)
    posture: PostureLabel = PostureLabel.UNKNOWN
    fall_risk_score: float = 0.0
    motion_energy: float = 0.0
    inactivity_sec: float = 0.0
    in_zone_name: Optional[str] = None


class TemporalSafetyAnalyzer:
    """
    Analyses posture, bounding-box geometry, keypoint movement, sudden vertical transitions,
    and post-fall immobility across multiple frames.

    Key design principle:
    - Does NOT classify a person calmly lying down as fallen.
    - Requires a sudden vertical transition (rapid hip/head drop) + horizontal/collapsed posture
      + post-fall immobility confirmation before raising POSSIBLE_FALL.
    """

    def __init__(self, thresholds: RuntimeThresholds) -> None:
        self.thresholds = thresholds
        self.states: Dict[int, PersonState] = {}

    def update_thresholds(self, thresholds: RuntimeThresholds) -> None:
        self.thresholds = thresholds

    def process_frame(
        self,
        persons: List[TrackedPerson],
        frame_width: int,
        frame_height: int,
        zones: List[RestrictedZone],
        timestamp: Optional[float] = None,
    ) -> Tuple[List[PersonTelemetry], List[SafetyEvent]]:
        now = timestamp if timestamp is not None else datetime.now(timezone.utc).timestamp()
        telemetry_list: List[PersonTelemetry] = []
        emitted_events: List[SafetyEvent] = []
        self._current_frame_height = max(frame_height, 1)

        active_ids = {p.person_id for p in persons}
        # Clean up stale person states after 10 seconds of absence
        for pid in list(self.states.keys()):
            if pid not in active_ids and self.states[pid].history:
                if now - self.states[pid].history[-1].timestamp > 10.0:
                    del self.states[pid]

        for person in persons:
            state = self.states.setdefault(
                person.person_id,
                PersonState(person_id=person.person_id, last_motion_time=now),
            )
            obs = self._extract_observation(person, now)

            # Update estimated upright height (only when upright so lying down doesn't shrink scale)
            bbox_h = max(1.0, person.bbox[3] - person.bbox[1])
            bbox_w = max(1.0, person.bbox[2] - person.bbox[0])
            if obs.torso_angle_deg < 30.0 and bbox_h > bbox_w:
                state.estimated_height = 0.85 * state.estimated_height + 0.15 * bbox_h
            else:
                state.estimated_height = max(state.estimated_height, 80.0)

            # Compute motion energy vs previous frame
            motion_energy = self._compute_motion_energy(state, obs)
            state.motion_energy = motion_energy
            if motion_energy >= 0.014:
                state.last_motion_time = now
            state.inactivity_sec = max(0.0, now - state.last_motion_time)

            state.history.append(obs)

            # 1. Classify posture & evaluate temporal fall risk
            fall_event = self._evaluate_fall_and_posture(state, obs, now)
            if fall_event:
                emitted_events.append(fall_event)

            # 2. Evaluate prolonged inactivity
            inactivity_event = self._evaluate_inactivity(state, now)
            if inactivity_event:
                emitted_events.append(inactivity_event)

            # 3. Evaluate unusual posture (sustained hunched/collapsed without fall)
            posture_event = self._evaluate_unusual_posture(state, obs, now)
            if posture_event:
                emitted_events.append(posture_event)

            # 4. Evaluate SOS hand gesture
            sos_event = self._evaluate_sos_gesture(state, obs, now)
            if sos_event:
                emitted_events.append(sos_event)

            # 5. Evaluate restricted zone entry
            zone_event = self._evaluate_zones(state, person, frame_width, frame_height, zones, now)
            if zone_event:
                emitted_events.append(zone_event)

            # 6. Evaluate wandering (excessive pacing/distance)
            wandering_event = self._evaluate_wandering(state, now)
            if wandering_event:
                emitted_events.append(wandering_event)

            x1, y1, x2, y2 = person.bbox
            telemetry_list.append(
                PersonTelemetry(
                    person_id=person.person_id,
                    posture=state.posture,
                    torso_angle_deg=round(obs.torso_angle_deg, 1),
                    motion_energy=round(state.motion_energy, 4),
                    inactivity_sec=round(state.inactivity_sec, 1),
                    fall_risk_score=round(state.fall_risk_score, 2),
                    sos_frames=state.sos_consecutive_frames,
                    in_restricted_zone=state.in_zone_name,
                    bbox_norm=(
                        round(x1 / max(frame_width, 1), 3),
                        round(y1 / max(frame_height, 1), 3),
                        round(x2 / max(frame_width, 1), 3),
                        round(y2 / max(frame_height, 1), 3),
                    ),
                )
            )

        return telemetry_list, emitted_events

    def _extract_observation(self, person: TrackedPerson, now: float) -> FrameObservation:
        x1, y1, x2, y2 = person.bbox
        bw = max(1.0, x2 - x1)
        bh = max(1.0, y2 - y1)
        kpts = person.keypoints

        fh = getattr(self, "_current_frame_height", 480)
        shoulder_vis = kpts[5, 2] > 0.4 or kpts[6, 2] > 0.4
        hip_vis = (kpts[11, 2] > 0.45 or kpts[12, 2] > 0.45) and (
            max(kpts[11, 1], kpts[12, 1]) < fh * 0.94
        )
        # Close-up / cropped-bottom webcam check: head in upper half, bottom cropped, and NOT wide horizontal
        closeup_cropped = (
            (y1 < fh * 0.45)
            and (y2 >= fh * 0.90)
            and not hip_vis
            and (bw / bh < 1.25)
        )

        shoulder_mid = self._midpoint(kpts[5], kpts[6], fallback=(x1 + bw * 0.5, y1 + bh * 0.25))
        hip_mid = self._midpoint(kpts[11], kpts[12], fallback=(x1 + bw * 0.5, y1 + bh * 0.65))
        head_y = float(kpts[0, 1]) if kpts[0, 2] > 0.25 else (y1 + bh * 0.12)

        if shoulder_vis and hip_vis:
            dx = shoulder_mid[0] - hip_mid[0]
            dy = hip_mid[1] - shoulder_mid[1]  # positive when upright (shoulder above hip)
            torso_angle = math.degrees(math.atan2(abs(dx), max(abs(dy), 1e-3)))
            if dy < 0:
                torso_angle = max(torso_angle, 80.0)
        elif closeup_cropped:
            # Person fills upper-to-bottom of frame (sitting/standing close to webcam)
            torso_angle = 8.0
        else:
            if bw / bh >= 1.30:
                torso_angle = 72.0
            elif shoulder_vis and head_y > shoulder_mid[1] + 20.0 and y1 >= fh * 0.45:
                torso_angle = 68.0
            else:
                torso_angle = 12.0

        return FrameObservation(
            timestamp=now,
            hip_y=hip_mid[1],
            head_y=head_y,
            center_x=(x1 + x2) * 0.5,
            center_y=(y1 + y2) * 0.5,
            torso_angle_deg=torso_angle,
            aspect_ratio=bw / bh,
            keypoints=kpts.copy(),
        )

    @staticmethod
    def _midpoint(
        p1: np.ndarray, p2: np.ndarray, fallback: Tuple[float, float]
    ) -> Tuple[float, float]:
        v1 = p1[2] > 0.2
        v2 = p2[2] > 0.2
        if v1 and v2:
            return ((float(p1[0]) + float(p2[0])) * 0.5, (float(p1[1]) + float(p2[1])) * 0.5)
        if v1:
            return (float(p1[0]), float(p1[1]))
        if v2:
            return (float(p2[0]), float(p2[1]))
        return fallback

    @staticmethod
    def _compute_motion_energy(state: PersonState, obs: FrameObservation) -> float:
        if not state.history:
            return 0.05
        prev = state.history[-1]
        valid = (obs.keypoints[:, 2] > 0.25) & (prev.keypoints[:, 2] > 0.25)
        if np.any(valid):
            diffs = np.linalg.norm(obs.keypoints[valid, :2] - prev.keypoints[valid, :2], axis=1)
            mean_disp = float(np.mean(diffs))
        else:
            mean_disp = math.hypot(obs.center_x - prev.center_x, obs.center_y - prev.center_y)
        return mean_disp / max(state.estimated_height, 40.0)

    def _compute_drop_velocity(self, state: PersonState, obs: FrameObservation, now: float) -> float:
        """Normalized downward velocity (positive = moving downward rapidly)."""
        best_vel = 0.0
        for past in reversed(state.history):
            dt = now - past.timestamp
            if 0.15 <= dt <= 1.2:
                hip_drop = (obs.hip_y - past.hip_y) / max(state.estimated_height, 40.0)
                head_drop = (obs.head_y - past.head_y) / max(state.estimated_height, 40.0)
                vel = max(hip_drop, head_drop) / dt
                best_vel = max(best_vel, vel)
        return best_vel

    def _compute_angle_spike(self, state: PersonState, obs: FrameObservation, now: float) -> float:
        """Rapid increase in torso angle (deg/sec) within the last 1.2s."""
        best_spike = 0.0
        for past in reversed(state.history):
            dt = now - past.timestamp
            if 0.15 <= dt <= 1.2:
                d_angle = obs.torso_angle_deg - past.torso_angle_deg
                if d_angle >= 35.0:
                    best_spike = max(best_spike, d_angle / dt)
        return best_spike

    def _evaluate_fall_and_posture(
        self, state: PersonState, obs: FrameObservation, now: float
    ) -> Optional[SafetyEvent]:
        is_horizontal = (
            obs.torso_angle_deg >= self.thresholds.fall_torso_angle_deg
            or (obs.aspect_ratio >= 1.30 and obs.torso_angle_deg >= 35.0)
        )
        drop_vel = self._compute_drop_velocity(state, obs, now)
        angle_spike = self._compute_angle_spike(state, obs, now)
        rapid_drop = (drop_vel >= self.thresholds.fall_drop_velocity_norm) or (angle_spike >= 35.0)

        # Update fall risk score smoothly
        angle_score = min(1.0, obs.torso_angle_deg / 80.0)
        vel_score = min(1.0, drop_vel / max(self.thresholds.fall_drop_velocity_norm, 0.1))

        if is_horizontal:
            if rapid_drop and state.fall_candidate_since is None:
                state.fall_candidate_since = now
            elif state.fall_candidate_since is not None:
                # Stay in fall candidate state while still horizontal
                pass

            if state.fall_candidate_since is not None:
                state.posture = PostureLabel.COLLAPSED
                immobile_elapsed = now - state.fall_candidate_since
                immobility_score = min(
                    1.0, immobile_elapsed / max(self.thresholds.fall_immobility_sec, 0.5)
                )
                state.fall_risk_score = min(1.0, 0.45 + 0.55 * immobility_score)

                if (
                    immobile_elapsed >= self.thresholds.fall_immobility_sec
                    and state.motion_energy < 0.055
                    and self._can_emit(state, EventType.POSSIBLE_FALL, now)
                ):
                    state.cooldowns[EventType.POSSIBLE_FALL] = now
                    return SafetyEvent(
                        id=f"evt-{uuid.uuid4().hex[:10]}",
                        event_type=EventType.POSSIBLE_FALL,
                        severity=AlertSeverity.CRITICAL,
                        person_id=state.person_id,
                        confidence=round(min(0.96, 0.72 + 0.2 * immobility_score), 2),
                        title="Possible Fall Detected",
                        description=(
                            f"Person {state.person_id} experienced a rapid downward transition "
                            f"(torso {obs.torso_angle_deg:.0f}°) followed by {immobile_elapsed:.1f}s "
                            f"of post-fall immobility."
                        ),
                        metadata={
                            "torso_angle_deg": round(obs.torso_angle_deg, 1),
                            "drop_velocity_norm": round(drop_vel, 3),
                            "immobility_sec": round(immobile_elapsed, 1),
                        },
                    )
            else:
                # Horizontal without sudden drop -> calm lying / resting (no false positive!)
                state.posture = PostureLabel.LYING_REST
                state.fall_risk_score = min(0.35, 0.2 * angle_score + 0.15 * vel_score)
        else:
            state.fall_candidate_since = None
            if obs.torso_angle_deg >= 32.0:
                state.posture = PostureLabel.HUNCHED
                state.fall_risk_score = min(0.55, 0.35 * angle_score + 0.2 * vel_score)
            elif obs.aspect_ratio >= 0.72:
                state.posture = PostureLabel.SITTING
                state.fall_risk_score = min(0.25, 0.15 * angle_score)
            else:
                state.posture = PostureLabel.STANDING
                state.fall_risk_score = min(0.2, 0.15 * vel_score)

        return None

    def _evaluate_inactivity(self, state: PersonState, now: float) -> Optional[SafetyEvent]:
        if (
            state.inactivity_sec >= self.thresholds.inactivity_threshold_sec
            and self._can_emit(state, EventType.PROLONGED_INACTIVITY, now)
        ):
            state.cooldowns[EventType.PROLONGED_INACTIVITY] = now
            return SafetyEvent(
                id=f"evt-{uuid.uuid4().hex[:10]}",
                event_type=EventType.PROLONGED_INACTIVITY,
                severity=AlertSeverity.WARNING,
                person_id=state.person_id,
                confidence=0.84,
                title="Prolonged Inactivity",
                description=(
                    f"Person {state.person_id} has shown minimal movement for "
                    f"{state.inactivity_sec:.0f}s (threshold {self.thresholds.inactivity_threshold_sec:.0f}s)."
                ),
                metadata={"inactivity_sec": round(state.inactivity_sec, 1)},
            )
        return None

    def _evaluate_unusual_posture(
        self, state: PersonState, obs: FrameObservation, now: float
    ) -> Optional[SafetyEvent]:
        if state.posture == PostureLabel.HUNCHED:
            if state.hunched_since is None:
                state.hunched_since = now
            elif (
                now - state.hunched_since >= 4.0
                and self._can_emit(state, EventType.UNUSUAL_POSTURE, now)
            ):
                state.cooldowns[EventType.UNUSUAL_POSTURE] = now
                return SafetyEvent(
                    id=f"evt-{uuid.uuid4().hex[:10]}",
                    event_type=EventType.UNUSUAL_POSTURE,
                    severity=AlertSeverity.WARNING,
                    person_id=state.person_id,
                    confidence=0.78,
                    title="Unusual Posture Observed",
                    description=(
                        f"Person {state.person_id} has maintained a hunched/leaning posture "
                        f"({obs.torso_angle_deg:.0f}°) for {now - state.hunched_since:.1f}s."
                    ),
                    metadata={"torso_angle_deg": round(obs.torso_angle_deg, 1)},
                )
        else:
            state.hunched_since = None
        return None

    def _evaluate_sos_gesture(
        self, state: PersonState, obs: FrameObservation, now: float
    ) -> Optional[SafetyEvent]:
        kpts = obs.keypoints
        ls, rs = kpts[5], kpts[6]
        lw, rw = kpts[9], kpts[10]
        nose = kpts[0]

        both_raised = (
            ls[2] > 0.25 and rs[2] > 0.25 and lw[2] > 0.25 and rw[2] > 0.25
            and lw[1] < ls[1] - 10.0
            and rw[1] < rs[1] - 10.0
        )
        one_high_above_head = (
            nose[2] > 0.25
            and (
                (lw[2] > 0.25 and lw[1] < nose[1] - 15.0)
                or (rw[2] > 0.25 and rw[1] < nose[1] - 15.0)
            )
        )

        if both_raised or one_high_above_head:
            state.sos_consecutive_frames += 1
        else:
            state.sos_consecutive_frames = max(0, state.sos_consecutive_frames - 1)

        if (
            state.sos_consecutive_frames >= self.thresholds.sos_hold_frames
            and self._can_emit(state, EventType.SOS_GESTURE, now)
        ):
            state.cooldowns[EventType.SOS_GESTURE] = now
            state.sos_consecutive_frames = 0
            return SafetyEvent(
                id=f"evt-{uuid.uuid4().hex[:10]}",
                event_type=EventType.SOS_GESTURE,
                severity=AlertSeverity.CRITICAL,
                person_id=state.person_id,
                confidence=0.89,
                title="SOS Hand Gesture Detected",
                description=(
                    f"Person {state.person_id} held a raised-hand SOS distress signal "
                    f"for {self.thresholds.sos_hold_frames} consecutive frames."
                ),
                metadata={"sos_hold_frames": self.thresholds.sos_hold_frames},
            )
        return None

    def _evaluate_zones(
        self,
        state: PersonState,
        person: TrackedPerson,
        frame_width: int,
        frame_height: int,
        zones: List[RestrictedZone],
        now: float,
    ) -> Optional[SafetyEvent]:
        x1, y1, x2, y2 = person.bbox
        # Foot/ground contact point in normalized coordinates
        fx = ((x1 + x2) * 0.5) / max(frame_width, 1)
        fy = y2 / max(frame_height, 1)

        matched_zone: Optional[RestrictedZone] = None
        for z in zones:
            if not z.enabled:
                continue
            zx1, zx2 = min(z.x1, z.x2), max(z.x1, z.x2)
            zy1, zy2 = min(z.y1, z.y2), max(z.y1, z.y2)
            if zx1 <= fx <= zx2 and zy1 <= fy <= zy2:
                matched_zone = z
                break

        state.in_zone_name = matched_zone.name if matched_zone else None
        if matched_zone and self._can_emit(state, EventType.DANGEROUS_ZONE_ENTRY, now):
            state.cooldowns[EventType.DANGEROUS_ZONE_ENTRY] = now
            return SafetyEvent(
                id=f"evt-{uuid.uuid4().hex[:10]}",
                event_type=EventType.DANGEROUS_ZONE_ENTRY,
                severity=matched_zone.severity,
                person_id=state.person_id,
                confidence=0.91,
                title=f"Restricted Zone Entry: {matched_zone.name}",
                description=(
                    f"Person {state.person_id} entered configured restricted zone "
                    f"'{matched_zone.name}'."
                ),
                metadata={"zone_id": matched_zone.id, "zone_name": matched_zone.name},
            )
        return None

    def _evaluate_wandering(self, state: PersonState, now: float) -> Optional[SafetyEvent]:
        if len(state.history) < 20:
            return None
        recent = [h for h in state.history if now - h.timestamp <= 15.0]
        if len(recent) < 15:
            return None

        total_dist = 0.0
        for i in range(1, len(recent)):
            total_dist += math.hypot(
                recent[i].center_x - recent[i - 1].center_x,
                recent[i].center_y - recent[i - 1].center_y,
            )
        norm_dist = total_dist / max(state.estimated_height, 40.0)
        if (
            norm_dist >= self.thresholds.wandering_distance_norm
            and self._can_emit(state, EventType.WANDERING, now)
        ):
            state.cooldowns[EventType.WANDERING] = now
            return SafetyEvent(
                id=f"evt-{uuid.uuid4().hex[:10]}",
                event_type=EventType.WANDERING,
                severity=AlertSeverity.INFO,
                person_id=state.person_id,
                confidence=0.76,
                title="Elevated Pacing / Wandering",
                description=(
                    f"Person {state.person_id} covered {norm_dist:.1f}x body-heights "
                    f"of movement in the last 15 seconds."
                ),
                metadata={"normalized_distance": round(norm_dist, 2)},
            )
        return None

    def _can_emit(self, state: PersonState, event_type: EventType, now: float) -> bool:
        last = state.cooldowns.get(event_type)
        if last is None:
            return True
        return (now - last) >= self.thresholds.alert_cooldown_sec
