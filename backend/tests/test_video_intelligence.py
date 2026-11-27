"""End-to-end tests for Video Upload, Analysis Engine, and Grounded Video QA."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app
from app.models.schemas import DemoScenario, RuntimeThresholds, VideoJobStatus
from app.storage.database import Database
from app.vision.demo_simulator import DemoSimulator
from app.vision.video_analyzer import VideoAnalysisEngine
from app.vision.video_qa import VideoQAEngine


def _create_sample_video(path: Path, fps: float = 10.0, num_frames: int = 55) -> None:
    """Write a real readable AVI video file using OpenCV."""
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (320, 240))
    for i in range(num_frames):
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        frame[:, :] = (25, 20, 15)
        cv2.putText(frame, f"Frame {i}", (20, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
        writer.write(frame)
    writer.release()


def test_video_upload_validation_stream_and_delete(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "vid.db"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("YOLO_CONFIG_DIR", str(tmp_path / "yolo_cfg"))
    monkeypatch.setenv("FORCE_DEMO_MODE", "true")
    monkeypatch.setenv("ELDERGUARD_API_KEY", "")
    get_settings.cache_clear()

    sample_avi = tmp_path / "sample.avi"
    _create_sample_video(sample_avi, fps=10.0, num_frames=30)

    app = create_app()
    with TestClient(app) as client:
        # 1. Reject unsupported extension
        r_bad = client.post(
            "/api/videos/upload",
            files={"file": ("notes.txt", b"not a video", "text/plain")},
        )
        assert r_bad.status_code == 400

        # 2. Reject corrupted video
        r_corrupt = client.post(
            "/api/videos/upload",
            files={"file": ("broken.mp4", b"corrupted-bytes", "video/mp4")},
        )
        assert r_corrupt.status_code == 400

        # 3. Upload valid video
        with sample_avi.open("rb") as f:
            r_up = client.post(
                "/api/videos/upload",
                files={"file": ("elderly_room.avi", f, "video/x-msvideo")},
            )
        assert r_up.status_code == 200
        job = r_up.json()
        job_id = job["id"]
        assert job["filename"] == "elderly_room.avi"
        assert job["duration_sec"] >= 2.5
        assert job["status"] == "queued"

        # 4. Stream video bytes
        r_stream = client.get(f"/api/videos/{job_id}/stream")
        assert r_stream.status_code == 200
        assert len(r_stream.content) > 100

        # 5. Delete video and verify cleanup
        r_del = client.delete(f"/api/videos/{job_id}")
        assert r_del.status_code == 200
        assert client.get(f"/api/videos/{job_id}").status_code == 404

    get_settings.cache_clear()


def test_video_analysis_engine_and_grounded_qa(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "qa.db"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("YOLO_CONFIG_DIR", str(tmp_path / "yolo_cfg"))
    get_settings.cache_clear()

    settings = get_settings()
    db = Database(settings.database_path)

    sample_avi = tmp_path / "fall_clip.avi"
    _create_sample_video(sample_avi, fps=10.0, num_frames=55)

    from app.models.schemas import VideoJobInfo

    job = VideoJobInfo(
        id="vid-testfall",
        filename="fall_clip.avi",
        file_size_bytes=sample_avi.stat().st_size,
        duration_sec=5.5,
        fps=10.0,
        width=320,
        height=240,
        total_frames=55,
    )
    db.save_video_job(job, str(sample_avi))

    sim = DemoSimulator()
    sim.scenario = DemoScenario.SUDDEN_FALL
    sim.scenario_started_at = 0.0

    def _provider(_frame_idx: int, ts_sec: float):
        _, persons = sim.next_frame(320, 240, now=ts_sec)
        return persons

    thresholds = RuntimeThresholds(
        fall_torso_angle_deg=52.0,
        fall_drop_velocity_norm=0.35,
        fall_immobility_sec=1.2,
        inactivity_threshold_sec=20.0,
        alert_cooldown_sec=10.0,
    )

    engine = VideoAnalysisEngine(settings=settings, db=db)
    completed = engine.analyze_job(
        job_id="vid-testfall",
        file_path=str(sample_avi),
        sample_fps=10.0,
        thresholds=thresholds,
        frame_provider=_provider,
    )

    assert completed.status == VideoJobStatus.COMPLETED
    assert completed.progress_pct == 100.0
    assert completed.summary is not None
    assert len(completed.summary.possible_fall_timestamps) >= 1

    observations = db.list_video_observations("vid-testfall")
    assert len(observations) > 10

    qa = VideoQAEngine()
    ans_fall = qa.answer("Did the elderly person fall?", completed, completed.events, observations)
    assert "possible fall" in ans_fall.answer.lower()
    assert len(ans_fall.citations) >= 1

    ans_count = qa.answer("How many people are visible?", completed, completed.events, observations)
    assert "1 unique" in ans_count.answer.lower()

    ans_summary = qa.answer("Summarize the entire video", completed, completed.events, observations)
    assert "chronological" in ans_summary.answer.lower()

    get_settings.cache_clear()
