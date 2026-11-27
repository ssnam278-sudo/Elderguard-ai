"""Context-grounded natural-language Question Answering engine for analyzed videos."""

from __future__ import annotations

import re
from typing import List

from ..models.schemas import (
    TimestampCitation,
    VideoActivityEvent,
    VideoAskResponse,
    VideoFrameObservation,
    VideoJobInfo,
)
from .video_analyzer import format_ts


class VideoQAEngine:
    """
    Answers user questions strictly from observed events, summary report, and frame telemetry.
    Never fabricates events or timestamps that were not detected in the video.
    """

    def answer(
        self,
        question: str,
        job: VideoJobInfo,
        events: List[VideoActivityEvent],
        observations: List[VideoFrameObservation],
    ) -> VideoAskResponse:
        q = question.strip().lower()
        summary = job.summary

        # 1. Specific timestamp lookup (e.g. "01:05" or "45s")
        ts_match = re.search(r"(\d{1,2}):(\d{2})", q)
        if ts_match:
            target_sec = int(ts_match.group(1)) * 60 + int(ts_match.group(2))
            return self._answer_at_timestamp(question, target_sec, events, observations)

        # 2. Fall-specific questions
        if any(k in q for k in ("fall", "fell", "fallen", "collapse", "drop")):
            falls = [e for e in events if e.activity == "possible_fall"]
            if falls:
                parts = [
                    f"Possible fall detected at {format_ts(e.timestamp_sec)} "
                    f"(confidence {int(e.confidence * 100)}%): {e.description}"
                    for e in falls
                ]
                getting_up = [e for e in events if e.activity == "getting_up" and e.timestamp_sec > falls[0].timestamp_sec]
                if getting_up:
                    parts.append(
                        f"Afterward, the person was observed getting up at {format_ts(getting_up[0].timestamp_sec)}."
                    )
                else:
                    parts.append("No getting-up transition was observed after the possible fall.")
                return VideoAskResponse(
                    question=question,
                    answer=" ".join(parts) + " Please verify manually in the video player.",
                    citations=[self._cite(e) for e in (falls + getting_up[:1])],
                )
            lying = [e for e in events if e.activity == "lying_down"]
            if lying:
                return VideoAskResponse(
                    question=question,
                    answer=(
                        f"No sudden fall was detected. The person was observed lying down calmly at "
                        f"{format_ts(lying[0].timestamp_sec)} without a preceding rapid vertical drop."
                    ),
                    citations=[self._cite(lying[0])],
                )
            return VideoAskResponse(
                question=question,
                answer="No fall or collapse was detected in the analyzed video frames.",
                citations=[],
            )

        # 3. Getting up after falling
        if any(k in q for k in ("get up", "got up", "stand up", "recover")):
            up_events = [e for e in events if e.activity == "getting_up"]
            if up_events:
                return VideoAskResponse(
                    question=question,
                    answer=(
                        f"Yes, the person was observed getting up from a horizontal posture at "
                        f"{', '.join(format_ts(e.timestamp_sec) for e in up_events)}."
                    ),
                    citations=[self._cite(e) for e in up_events],
                )
            return VideoAskResponse(
                question=question,
                answer="No getting-up transition from a horizontal posture was observed in the video.",
                citations=[],
            )

        # 4. Inactivity questions
        if any(k in q for k in ("inactive", "inactivity", "still", "immobile", "not moving")):
            periods = summary.inactivity_periods if summary else []
            inact_events = [e for e in events if e.activity == "prolonged_inactivity"]
            if periods:
                desc = "; ".join(
                    f"{format_ts(p['start_sec'])}–{format_ts(p['end_sec'])} ({p['duration_sec']:.1f}s)"
                    for p in periods
                )
                cites = [
                    TimestampCitation(
                        timestamp_sec=p["start_sec"],
                        label=format_ts(p["start_sec"]),
                        activity="inactivity",
                        confidence=0.85,
                    )
                    for p in periods[:4]
                ]
                return VideoAskResponse(
                    question=question,
                    answer=f"Observed low-movement/inactivity periods: {desc}.",
                    citations=cites,
                )
            if inact_events:
                return VideoAskResponse(
                    question=question,
                    answer=inact_events[0].description,
                    citations=[self._cite(e) for e in inact_events],
                )
            return VideoAskResponse(
                question=question,
                answer="No prolonged inactivity periods were detected in the analyzed frames.",
                citations=[],
            )

        # 5. Walking / gait questions
        if any(k in q for k in ("walk", "walking", "gait", "moving")):
            walk_events = [e for e in events if e.activity == "walking"]
            if walk_events:
                return VideoAskResponse(
                    question=question,
                    answer=(
                        f"Walking was observed starting at "
                        f"{', '.join(format_ts(e.timestamp_sec) for e in walk_events[:5])}. "
                        "Note: Pose tracking measures upright displacement, not clinical gait diagnosis."
                    ),
                    citations=[self._cite(e) for e in walk_events[:5]],
                )
            return VideoAskResponse(
                question=question,
                answer="No sustained walking segments were observed in the analyzed video.",
                citations=[],
            )

        # 6. Sitting / lying down
        if any(k in q for k in ("sit", "sat", "chair", "lie", "lying")):
            sit_events = [e for e in events if e.activity in ("sitting", "lying_down")]
            if sit_events:
                lines = [f"{format_ts(e.timestamp_sec)}: {e.description}" for e in sit_events[:6]]
                return VideoAskResponse(
                    question=question,
                    answer="Observed sitting/lying transitions: " + " | ".join(lines),
                    citations=[self._cite(e) for e in sit_events[:6]],
                )
            return VideoAskResponse(
                question=question,
                answer="No sitting or lying-down transitions were detected.",
                citations=[],
            )

        # 7. How many people
        if any(k in q for k in ("how many", "people", "persons", "visible")):
            ids = sorted({p.person_id for obs in observations for p in obs.persons})
            entry_events = [e for e in events if e.activity == "person_detected"]
            return VideoAskResponse(
                question=question,
                answer=(
                    f"{len(ids)} unique tracked person ID(s) were visible in the video "
                    f"({', '.join(f'Person #{i}' for i in ids) if ids else 'none'})."
                ),
                citations=[self._cite(e) for e in entry_events[:5]],
            )

        # 8. Dangerous activity / safety concerns
        if any(k in q for k in ("danger", "unsafe", "risk", "concern", "emergency", "alert")):
            risky = [e for e in events if e.risk_level.value in ("critical", "high", "medium")]
            if risky:
                lines = [f"{format_ts(e.timestamp_sec)} [{e.risk_level.value.upper()}]: {e.description}" for e in risky[:6]]
                return VideoAskResponse(
                    question=question,
                    answer="Potential safety concerns observed: " + " | ".join(lines),
                    citations=[self._cite(e) for e in risky[:6]],
                )
            return VideoAskResponse(
                question=question,
                answer="No medium, high, or critical safety risks were detected in this video.",
                citations=[],
            )

        # 9. Chronological timeline or full summary
        if any(k in q for k in ("chronological", "timeline", "order", "summarize", "summary", "entire", "what is the person doing")):
            if not events:
                return VideoAskResponse(
                    question=question,
                    answer="No human activity events were detected in the uploaded video.",
                    citations=[],
                )
            chron = [f"{format_ts(e.timestamp_sec)} — {e.description}" for e in events[:12]]
            prefix = (summary.overall_summary + " ") if summary else ""
            return VideoAskResponse(
                question=question,
                answer=prefix + "Chronological events: " + " | ".join(chron),
                citations=[self._cite(e) for e in events[:8]],
            )

        # Default grounded fallback
        if events:
            top = events[:6]
            return VideoAskResponse(
                question=question,
                answer=(
                    f"Based on the analyzed video ({format_ts(job.duration_sec)}), "
                    f"here are the primary observed events: "
                    + " | ".join(f"{format_ts(e.timestamp_sec)}: {e.description}" for e in top)
                ),
                citations=[self._cite(e) for e in top],
            )
        return VideoAskResponse(
            question=question,
            answer="No human detections or activity events were recorded in this video.",
            citations=[],
        )

    def _answer_at_timestamp(
        self,
        question: str,
        target_sec: int,
        events: List[VideoActivityEvent],
        observations: List[VideoFrameObservation],
    ) -> VideoAskResponse:
        nearby = [e for e in events if abs(e.timestamp_sec - target_sec) <= 5.0]
        nearest_obs = min(
            observations,
            key=lambda o: abs(o.timestamp_sec - target_sec),
            default=None,
        )
        parts = []
        if nearest_obs and nearest_obs.persons:
            p_desc = ", ".join(
                f"Person #{p.person_id} ({p.posture}, fall risk {int(p.fall_risk_score * 100)}%)"
                for p in nearest_obs.persons
            )
            parts.append(f"At {format_ts(nearest_obs.timestamp_sec)}: {p_desc}.")
        if nearby:
            parts.append("Nearby events: " + " | ".join(f"{format_ts(e.timestamp_sec)}: {e.description}" for e in nearby))
        if not parts:
            parts.append(f"No tracked person or event was observed around {format_ts(target_sec)}.")
        return VideoAskResponse(
            question=question,
            answer=" ".join(parts),
            citations=[self._cite(e) for e in nearby[:4]],
        )

    @staticmethod
    def _cite(event: VideoActivityEvent) -> TimestampCitation:
        return TimestampCitation(
            timestamp_sec=event.timestamp_sec,
            label=format_ts(event.timestamp_sec),
            activity=event.activity,
            confidence=event.confidence,
        )
