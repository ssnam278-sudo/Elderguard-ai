"""Unit tests for the multi-frame TemporalSafetyAnalyzer."""

from __future__ import annotations

import numpy as np

from app.models.schemas import (
    AlertSeverity,
    DemoScenario,
    EventType,
    PostureLabel,
    RestrictedZone,
    RuntimeThresholds,
)
from app.vision.demo_simulator import DemoSimulator
from app.vision.pose_detector import TrackedPerson
from app.vision.temporal_analyzer import TemporalSafetyAnalyzer


def _make_thresholds(**overrides) -> RuntimeThresholds:
    defaults = dict(
        fall_torso_angle_deg=52.0,
        fall_drop_velocity_norm=0.35,
        fall_immobility_sec=1.5,
        inactivity_threshold_sec=5.0,
        sos_hold_frames=4,
        wandering_distance_norm=2.0,
        alert_cooldown_sec=10.0,
    )
    defaults.update(overrides)
    return RuntimeThresholds(**defaults)


def test_calm_lying_down_is_not_classified_as_fall() -> None:
    """A person calmly lying horizontally without a sudden drop must be LYING_REST, not POSSIBLE_FALL."""
    analyzer = TemporalSafetyAnalyzer(_make_thresholds())
    sim = DemoSimulator()
    sim.set_scenario(DemoScenario.CALM_LYING)

    events_all = []
    telemetry_last = []
    t = 1000.0
    for i in range(45):
        _, persons = sim.next_frame(640, 480, now=t + i * 0.1)
        telemetry_last, evts = analyzer.process_frame(persons, 640, 480, [], timestamp=t + i * 0.1)
        events_all.extend(evts)

    assert len(telemetry_last) == 1
    assert telemetry_last[0].posture == PostureLabel.LYING_REST
    assert all(e.event_type != EventType.POSSIBLE_FALL for e in events_all)


def test_sudden_fall_with_immobility_triggers_possible_fall() -> None:
    """A rapid vertical drop into horizontal posture + immobility must trigger POSSIBLE_FALL."""
    analyzer = TemporalSafetyAnalyzer(_make_thresholds(fall_immobility_sec=1.2))
    sim = DemoSimulator()
    sim.scenario = DemoScenario.SUDDEN_FALL
    sim.scenario_started_at = 1000.0

    events_all = []
    for i in range(55):
        now = 1000.0 + i * 0.1
        _, persons = sim.next_frame(640, 480, now=now)
        _, evts = analyzer.process_frame(persons, 640, 480, [], timestamp=now)
        events_all.extend(evts)

    fall_events = [e for e in events_all if e.event_type == EventType.POSSIBLE_FALL]
    assert len(fall_events) == 1  # Cooldown prevents duplicate spam
    assert fall_events[0].severity == AlertSeverity.CRITICAL
    assert "verify manually" in fall_events[0].disclaimer.lower()


def test_sos_gesture_detection() -> None:
    """Holding raised hands above shoulders/head for N frames triggers SOS_GESTURE."""
    analyzer = TemporalSafetyAnalyzer(_make_thresholds(sos_hold_frames=4))
    sim = DemoSimulator()
    sim.scenario = DemoScenario.SOS_GESTURE
    sim.scenario_started_at = 2000.0

    events_all = []
    for i in range(10):
        now = 2000.0 + i * 0.1
        _, persons = sim.next_frame(640, 480, now=now)
        _, evts = analyzer.process_frame(persons, 640, 480, [], timestamp=now)
        events_all.extend(evts)

    sos_events = [e for e in events_all if e.event_type == EventType.SOS_GESTURE]
    assert len(sos_events) == 1
    assert sos_events[0].severity == AlertSeverity.CRITICAL


def test_restricted_zone_entry() -> None:
    """Entering an enabled restricted zone emits DANGEROUS_ZONE_ENTRY."""
    analyzer = TemporalSafetyAnalyzer(_make_thresholds())
    zone = RestrictedZone(
        id="z1",
        name="Stairwell",
        x1=0.70,
        y1=0.10,
        x2=0.98,
        y2=0.95,
        severity=AlertSeverity.WARNING,
        enabled=True,
    )
    kpts = np.zeros((17, 3), dtype=np.float32)
    kpts[:, 2] = 0.9
    kpts[0] = [520, 140, 0.9]
    kpts[5] = [505, 180, 0.9]
    kpts[6] = [535, 180, 0.9]
    kpts[11] = [510, 260, 0.9]
    kpts[12] = [530, 260, 0.9]

    person = TrackedPerson(person_id=7, bbox=(495, 130, 545, 360), confidence=0.95, keypoints=kpts)
    telemetry, events = analyzer.process_frame([person], 640, 480, [zone], timestamp=3000.0)

    assert telemetry[0].in_restricted_zone == "Stairwell"
    assert any(e.event_type == EventType.DANGEROUS_ZONE_ENTRY for e in events)


def test_prolonged_inactivity_triggers_warning() -> None:
    """Zero movement beyond inactivity_threshold_sec triggers PROLONGED_INACTIVITY."""
    analyzer = TemporalSafetyAnalyzer(_make_thresholds(inactivity_threshold_sec=5.0))
    sim = DemoSimulator()
    sim.scenario = DemoScenario.PROLONGED_INACTIVITY
    sim.scenario_started_at = 4000.0

    events_all = []
    for i in range(65):
        now = 4000.0 + i * 0.1
        _, persons = sim.next_frame(640, 480, now=now)
        _, evts = analyzer.process_frame(persons, 640, 480, [], timestamp=now)
        events_all.extend(evts)

    assert any(e.event_type == EventType.PROLONGED_INACTIVITY for e in events_all)


def test_closeup_sitting_webcam_does_not_trigger_fall_risk() -> None:
    """Close-up upper-body webcam framing (wide bbox, hips/legs cropped) must not report 100% fall risk."""
    analyzer = TemporalSafetyAnalyzer(_make_thresholds())
    kpts = np.zeros((17, 3), dtype=np.float32)
    # Nose above shoulders; hips/knees/ankles out of frame (conf=0)
    kpts[0] = [320, 120, 0.95]
    kpts[5] = [240, 220, 0.92]
    kpts[6] = [400, 220, 0.92]
    kpts[11] = [260, 470, 0.35]  # noisy edge hip
    kpts[12] = [380, 470, 0.35]

    # Wide close-up bbox (bw=340, bh=260 -> aspect_ratio=1.31)
    person = TrackedPerson(person_id=1, bbox=(150, 80, 490, 475), confidence=0.95, keypoints=kpts)
    events_all = []
    telemetry = []
    for i in range(30):
        telemetry, evts = analyzer.process_frame([person], 640, 480, [], timestamp=5000.0 + i * 0.1)
        events_all.extend(evts)

    assert telemetry[0].fall_risk_score < 0.25
    assert telemetry[0].posture != PostureLabel.COLLAPSED
    assert all(e.event_type != EventType.POSSIBLE_FALL for e in events_all)
