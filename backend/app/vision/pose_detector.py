"""YOLO11 Pose detection + ByteTrack multi-person tracking."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import List, Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger("elderguard.pose")

# Standard COCO 17-keypoint skeleton pairs for visualization
COCO_SKELETON: List[Tuple[int, int]] = [
    (0, 1), (0, 2), (1, 3), (2, 4),
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
    (5, 11), (6, 12), (11, 12),
    (11, 13), (13, 15), (12, 14), (14, 16),
]


@dataclass
class TrackedPerson:
    """Single tracked person detection with bounding box and 17 COCO keypoints."""

    person_id: int
    bbox: Tuple[float, float, float, float]  # x1, y1, x2, y2 in pixels
    confidence: float
    keypoints: np.ndarray  # shape (17, 3) -> x, y, conf


class SimpleIoUTracker:
    """Lightweight fallback tracker when Ultralytics ByteTrack dependencies are unavailable."""

    def __init__(self, iou_threshold: float = 0.3, max_age: int = 15) -> None:
        self.iou_threshold = iou_threshold
        self.max_age = max_age
        self._next_id = 1
        self._tracks: dict[int, Tuple[Tuple[float, float, float, float], int]] = {}

    def assign_ids(self, bboxes: List[Tuple[float, float, float, float]]) -> List[int]:
        assigned: List[int] = []
        used_tracks: set[int] = set()

        for box in bboxes:
            best_id = None
            best_iou = self.iou_threshold
            for tid, (tbox, _) in self._tracks.items():
                if tid in used_tracks:
                    continue
                iou = self._iou(box, tbox)
                if iou > best_iou:
                    best_iou = iou
                    best_id = tid

            if best_id is None:
                best_id = self._next_id
                self._next_id += 1
            used_tracks.add(best_id)
            self._tracks[best_id] = (box, 0)
            assigned.append(best_id)

        # Age unmatched tracks
        expired = []
        for tid in list(self._tracks.keys()):
            if tid not in used_tracks:
                tbox, age = self._tracks[tid]
                if age + 1 > self.max_age:
                    expired.append(tid)
                else:
                    self._tracks[tid] = (tbox, age + 1)
        for tid in expired:
            del self._tracks[tid]

        return assigned

    @staticmethod
    def _iou(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
        x1 = max(a[0], b[0])
        y1 = max(a[1], b[1])
        x2 = min(a[2], b[2])
        y2 = min(a[3], b[3])
        inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
        area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
        area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
        union = area_a + area_b - inter
        return inter / union if union > 1e-6 else 0.0


class PoseDetector:
    """Wrapper around Ultralytics YOLO11 Pose with ByteTrack and graceful fallback."""

    def __init__(
        self,
        model_path: str = "yolo11n-pose.pt",
        confidence: float = 0.45,
        yolo_config_dir: Optional[str] = None,
        imgsz: int = 320,
        use_bytetrack: bool = True,
    ) -> None:
        self.model_path = model_path
        self.confidence = confidence
        self.imgsz = imgsz
        self.model = None
        self.model_loaded = False
        self.error_message: Optional[str] = None
        self._fallback_tracker = SimpleIoUTracker(iou_threshold=0.15, max_age=10)
        self._bytetrack_available = use_bytetrack

        if yolo_config_dir:
            os.environ["YOLO_CONFIG_DIR"] = yolo_config_dir

    def load(self) -> bool:
        """Attempt to load YOLO11 Pose model. Returns True on success."""
        try:
            from ultralytics import YOLO

            self.model = YOLO(self.model_path)
            self.model_loaded = True
            self.error_message = None
            logger.info("Loaded YOLO pose model: %s", self.model_path)
            return True
        except Exception as exc:
            self.model = None
            self.model_loaded = False
            self.error_message = f"Failed to load YOLO model ({self.model_path}): {exc}"
            logger.warning(self.error_message)
            return False

    def detect_and_track(self, frame: np.ndarray) -> List[TrackedPerson]:
        """Run YOLO11 Pose + ByteTrack on a BGR frame."""
        if not self.model_loaded or self.model is None:
            return []

        results = None
        if self._bytetrack_available:
            try:
                results = self.model.track(
                    frame,
                    persist=True,
                    tracker="bytetrack.yaml",
                    conf=self.confidence,
                    imgsz=self.imgsz,
                    verbose=False,
                )
            except Exception as exc:
                logger.warning("ByteTrack unavailable (%s), falling back to IoU tracker.", exc)
                self._bytetrack_available = False

        if results is None:
            results = self.model.predict(
                frame,
                conf=self.confidence,
                imgsz=self.imgsz,
                verbose=False,
            )

        if not results:
            return []

        res = results[0]
        if res.boxes is None or len(res.boxes) == 0:
            return []

        boxes_xyxy = res.boxes.xyxy.cpu().numpy()
        confs = res.boxes.conf.cpu().numpy()
        track_ids = (
            res.boxes.id.int().cpu().numpy().tolist()
            if res.boxes.id is not None
            else self._fallback_tracker.assign_ids([tuple(map(float, b)) for b in boxes_xyxy])
        )

        if res.keypoints is not None and res.keypoints.data is not None:
            kpts_data = res.keypoints.data.cpu().numpy()  # (N, 17, 3)
        else:
            kpts_data = np.zeros((len(boxes_xyxy), 17, 3), dtype=np.float32)

        tracked: List[TrackedPerson] = []
        for idx in range(len(boxes_xyxy)):
            x1, y1, x2, y2 = map(float, boxes_xyxy[idx])
            tracked.append(
                TrackedPerson(
                    person_id=int(track_ids[idx]),
                    bbox=(x1, y1, x2, y2),
                    confidence=float(confs[idx]),
                    keypoints=kpts_data[idx],
                )
            )
        return tracked


def draw_pose_overlay(
    frame: np.ndarray,
    persons: List[TrackedPerson],
    postures: dict[int, str],
    fall_risks: dict[int, float],
) -> np.ndarray:
    """Draw privacy-friendly skeleton, bounding box, ID, and posture badges."""
    annotated = frame.copy()

    for person in persons:
        pid = person.person_id
        x1, y1, x2, y2 = map(int, person.bbox)
        risk = fall_risks.get(pid, 0.0)
        posture = postures.get(pid, "unknown")

        if risk >= 0.75 or posture == "collapsed":
            color = (68, 68, 239)  # Red (BGR)
        elif risk >= 0.4 or posture in ("hunched", "lying_rest"):
            color = (11, 158, 245)  # Amber (BGR)
        else:
            color = (129, 185, 16)  # Emerald (BGR)

        cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)

        # Draw skeleton connections
        kpts = person.keypoints
        for i, j in COCO_SKELETON:
            if kpts[i, 2] > 0.25 and kpts[j, 2] > 0.25:
                pt1 = (int(kpts[i, 0]), int(kpts[i, 1]))
                pt2 = (int(kpts[j, 0]), int(kpts[j, 1]))
                cv2.line(annotated, pt1, pt2, (245, 200, 56), 2, cv2.LINE_AA)

        # Draw keypoints
        for k in range(17):
            if kpts[k, 2] > 0.25:
                pt = (int(kpts[k, 0]), int(kpts[k, 1]))
                cv2.circle(annotated, pt, 4, color, -1, cv2.LINE_AA)

        label = f"ID {pid} | {posture.upper()} | Risk {int(risk * 100)}%"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        cv2.rectangle(annotated, (x1, max(0, y1 - th - 10)), (x1 + tw + 10, y1), color, -1)
        cv2.putText(
            annotated,
            label,
            (x1 + 5, max(12, y1 - 5)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

    return annotated
