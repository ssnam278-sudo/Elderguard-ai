"""Synthetic room & 17-keypoint human pose generator for Demo Mode."""

from __future__ import annotations

import math
import time
from typing import List, Tuple

import cv2
import numpy as np

from ..models.schemas import DemoScenario
from .pose_detector import TrackedPerson


class DemoSimulator:
    """Generates realistic animated room frames and COCO-17 skeletons for Demo Mode."""

    def __init__(self) -> None:
        self.scenario: DemoScenario = DemoScenario.NORMAL_WALK
        self.scenario_started_at: float = time.time()

    def set_scenario(self, scenario: DemoScenario) -> None:
        self.scenario = scenario
        self.scenario_started_at = time.time()

    def next_frame(
        self, width: int = 640, height: int = 480, now: float | None = None
    ) -> Tuple[np.ndarray, List[TrackedPerson]]:
        t = now if now is not None else time.time()
        elapsed = t - self.scenario_started_at

        frame = self._render_room_background(width, height, elapsed)
        person = self._build_person(width, height, elapsed)
        return frame, [person]

    def _render_room_background(self, w: int, h: int, elapsed: float) -> np.ndarray:
        frame = np.zeros((h, w, 3), dtype=np.uint8)
        # Dark navy/slate architectural room gradient
        frame[:, :] = (28, 22, 16)
        cv2.line(frame, (0, int(h * 0.72)), (w, int(h * 0.72)), (55, 48, 40), 2)

        # Subtle floor grid
        for x in range(0, w, 64):
            cv2.line(frame, (x, int(h * 0.72)), (x, h), (38, 32, 26), 1)
        for y in range(int(h * 0.72), h, 36):
            cv2.line(frame, (0, y), (w, y), (38, 32, 26), 1)

        # Sofa / bed silhouette on left
        cv2.rectangle(
            frame,
            (int(w * 0.05), int(h * 0.58)),
            (int(w * 0.34), int(h * 0.75)),
            (46, 40, 34),
            -1,
        )
        cv2.rectangle(
            frame,
            (int(w * 0.05), int(h * 0.58)),
            (int(w * 0.34), int(h * 0.75)),
            (72, 65, 58),
            1,
        )
        cv2.putText(
            frame,
            "REST AREA",
            (int(w * 0.07), int(h * 0.65)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.42,
            (130, 140, 155),
            1,
            cv2.LINE_AA,
        )

        # Demo mode watermark
        cv2.putText(
            frame,
            f"DEMO SIMULATOR | {self.scenario.value.upper()} ({elapsed:.1f}s)",
            (14, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (225, 185, 85),
            1,
            cv2.LINE_AA,
        )
        return frame

    def _build_person(self, w: int, h: int, elapsed: float) -> TrackedPerson:
        if self.scenario == DemoScenario.NORMAL_WALK:
            cx = w * (0.45 + 0.16 * math.sin(elapsed * 0.9))
            cy = h * 0.52
            return self._upright_person(1, cx, cy, scale=h * 0.42, walk_phase=elapsed * 3.5)

        if self.scenario == DemoScenario.CALM_LYING:
            # Person is calmly resting horizontally on the sofa/bed (no sudden drop!)
            cx = w * 0.22
            cy = h * 0.62
            return self._horizontal_person(1, cx, cy, scale=h * 0.38, subtle_breathe=elapsed)

        if self.scenario == DemoScenario.SUDDEN_FALL:
            cx = w * 0.52
            if elapsed < 1.2:
                # Standing upright before fall
                return self._upright_person(1, cx, h * 0.50, scale=h * 0.44, walk_phase=elapsed * 2.0)
            elif elapsed < 1.7:
                # Rapid downward transition over 0.5s
                frac = (elapsed - 1.2) / 0.5
                cy = h * (0.50 + 0.22 * frac)
                angle = frac * 84.0
                return self._tilted_person(1, cx, cy, scale=h * 0.44, angle_deg=angle)
            else:
                # Post-fall immobility on floor
                return self._horizontal_person(1, cx, h * 0.74, scale=h * 0.42, subtle_breathe=0.0)

        if self.scenario == DemoScenario.SOS_GESTURE:
            cx = w * 0.48
            cy = h * 0.52
            return self._upright_person(
                1, cx, cy, scale=h * 0.43, walk_phase=0.0, hands_up=True, wave_t=elapsed
            )

        if self.scenario == DemoScenario.ZONE_ENTRY:
            # Walk into right-side restricted zone (x >= 0.72)
            frac = min(1.0, elapsed / 2.5)
            cx = w * (0.45 + 0.38 * frac)
            cy = h * 0.54
            return self._upright_person(1, cx, cy, scale=h * 0.42, walk_phase=elapsed * 4.0)

        # PROLONGED_INACTIVITY
        cx = w * 0.46
        cy = h * 0.54
        return self._upright_person(1, cx, cy, scale=h * 0.42, walk_phase=0.0, frozen=True)

    @staticmethod
    def _upright_person(
        pid: int,
        cx: float,
        cy: float,
        scale: float,
        walk_phase: float = 0.0,
        hands_up: bool = False,
        wave_t: float = 0.0,
        frozen: bool = False,
    ) -> TrackedPerson:
        kpts = np.zeros((17, 3), dtype=np.float32)
        kpts[:, 2] = 0.92
        sway = 0.0 if frozen else math.sin(walk_phase) * (scale * 0.08)

        head_y = cy - scale * 0.45
        sh_y = cy - scale * 0.28
        hip_y = cy + scale * 0.05
        knee_y = cy + scale * 0.28
        ankle_y = cy + scale * 0.50

        kpts[0] = [cx, head_y, 0.95]  # nose
        kpts[1] = [cx - 6, head_y - 4, 0.9]
        kpts[2] = [cx + 6, head_y - 4, 0.9]
        kpts[3] = [cx - 11, head_y, 0.85]
        kpts[4] = [cx + 11, head_y, 0.85]

        kpts[5] = [cx - scale * 0.14, sh_y, 0.95]
        kpts[6] = [cx + scale * 0.14, sh_y, 0.95]

        if hands_up:
            wave = math.sin(wave_t * 6.0) * 10.0
            kpts[7] = [cx - scale * 0.22, sh_y - scale * 0.15, 0.92]
            kpts[8] = [cx + scale * 0.22, sh_y - scale * 0.15, 0.92]
            kpts[9] = [cx - scale * 0.18 + wave, head_y - scale * 0.18, 0.95]
            kpts[10] = [cx + scale * 0.18 - wave, head_y - scale * 0.18, 0.95]
        else:
            kpts[7] = [cx - scale * 0.18, sh_y + scale * 0.16, 0.9]
            kpts[8] = [cx + scale * 0.18, sh_y + scale * 0.16, 0.9]
            kpts[9] = [cx - scale * 0.20 - sway, hip_y, 0.9]
            kpts[10] = [cx + scale * 0.20 + sway, hip_y, 0.9]

        kpts[11] = [cx - scale * 0.10, hip_y, 0.95]
        kpts[12] = [cx + scale * 0.10, hip_y, 0.95]
        kpts[13] = [cx - scale * 0.11 + sway * 0.5, knee_y, 0.9]
        kpts[14] = [cx + scale * 0.11 - sway * 0.5, knee_y, 0.9]
        kpts[15] = [cx - scale * 0.12 + sway, ankle_y, 0.9]
        kpts[16] = [cx + scale * 0.12 - sway, ankle_y, 0.9]

        xs = kpts[:, 0]
        ys = kpts[:, 1]
        bbox = (float(np.min(xs) - 18), float(np.min(ys) - 16), float(np.max(xs) + 18), float(np.max(ys) + 12))
        return TrackedPerson(person_id=pid, bbox=bbox, confidence=0.94, keypoints=kpts)

    @staticmethod
    def _tilted_person(
        pid: int, cx: float, cy: float, scale: float, angle_deg: float
    ) -> TrackedPerson:
        base = DemoSimulator._upright_person(pid, 0.0, 0.0, scale)
        rad = math.radians(angle_deg)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        kpts = base.keypoints.copy()
        for i in range(17):
            x, y = kpts[i, 0], kpts[i, 1]
            kpts[i, 0] = cx + x * cos_a - y * sin_a
            kpts[i, 1] = cy + x * sin_a + y * cos_a
        xs, ys = kpts[:, 0], kpts[:, 1]
        bbox = (float(np.min(xs) - 16), float(np.min(ys) - 16), float(np.max(xs) + 16), float(np.max(ys) + 16))
        return TrackedPerson(person_id=pid, bbox=bbox, confidence=0.91, keypoints=kpts)

    @staticmethod
    def _horizontal_person(
        pid: int, cx: float, cy: float, scale: float, subtle_breathe: float = 0.0
    ) -> TrackedPerson:
        breathe = math.sin(subtle_breathe * 1.5) * 1.5 if subtle_breathe > 0 else 0.0
        return DemoSimulator._tilted_person(pid, cx, cy + breathe, scale, angle_deg=86.0)
