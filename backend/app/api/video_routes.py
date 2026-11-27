"""API endpoints for Video Upload, Background Analysis, Seeking Stream, and Grounded AI QA."""

from __future__ import annotations

import logging
import mimetypes
import threading
import uuid
from pathlib import Path
from typing import List

import cv2
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse

from ..config import Settings
from ..models.schemas import (
    VideoAnalyzeRequest,
    VideoAskRequest,
    VideoAskResponse,
    VideoFrameObservation,
    VideoJobInfo,
    VideoJobStatus,
)
from ..storage.database import Database
from ..vision.video_analyzer import VideoAnalysisEngine
from ..vision.video_qa import VideoQAEngine
from .auth import verify_api_key

logger = logging.getLogger("elderguard.video_api")

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv"}

video_router = APIRouter(prefix="/api/videos", tags=["video-intelligence"])


def _get_db(request: Request) -> Database:
    return request.app.state.db


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


@video_router.post("/upload", response_model=VideoJobInfo, dependencies=[Depends(verify_api_key)])
async def upload_video(
    file: UploadFile = File(...),
    db: Database = Depends(_get_db),
    settings: Settings = Depends(_get_settings),
) -> VideoJobInfo:
    """Upload MP4/MOV/AVI/MKV video in streaming chunks, validate integrity, and create a job."""
    orig_name = Path(file.filename or "upload.mp4").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format '{ext}'. Allowed: MP4, MOV, AVI, MKV.",
        )

    job_id = f"vid-{uuid.uuid4().hex[:10]}"
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest_path = upload_dir / f"{job_id}{ext}"

    max_bytes = settings.max_upload_mb * 1024 * 1024
    written = 0
    try:
        with dest_path.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"File exceeds {settings.max_upload_mb} MB upload limit.",
                    )
                out.write(chunk)
    except HTTPException:
        dest_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Failed to save upload: {exc}")

    # Validate video metadata with OpenCV
    cap = cv2.VideoCapture(str(dest_path))
    if not cap.isOpened():
        cap.release()
        dest_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file appears corrupted or unreadable by OpenCV.",
        )

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    ok_first, _ = cap.read()
    cap.release()

    if not ok_first or width <= 0 or height <= 0:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Video stream contains no readable frames.",
        )

    safe_fps = fps if fps > 0.1 else 25.0
    duration_sec = round(total_frames / safe_fps, 2) if total_frames > 0 else 0.0
    if duration_sec > settings.max_video_duration_sec:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Video duration ({duration_sec:.0f}s) exceeds {settings.max_video_duration_sec}s limit.",
        )

    job = VideoJobInfo(
        id=job_id,
        filename=orig_name,
        file_size_bytes=written,
        duration_sec=duration_sec,
        fps=round(safe_fps, 2),
        width=width,
        height=height,
        total_frames=total_frames,
        status=VideoJobStatus.QUEUED,
    )
    db.save_video_job(job, str(dest_path))
    return job


@video_router.post("/{job_id}/analyze", response_model=VideoJobInfo, dependencies=[Depends(verify_api_key)])
async def start_video_analysis(
    job_id: str,
    body: VideoAnalyzeRequest = VideoAnalyzeRequest(),
    request: Request = None,
    db: Database = Depends(_get_db),
    settings: Settings = Depends(_get_settings),
) -> VideoJobInfo:
    """Trigger background YOLO11 Pose + temporal activity analysis for an uploaded video."""
    loaded = db.get_video_job(job_id)
    if not loaded:
        raise HTTPException(status_code=404, detail="Video job not found.")
    job, file_path = loaded
    if job.status == VideoJobStatus.PROCESSING:
        return job

    thresholds = request.app.state.pipeline.thresholds if request else None
    notifier = request.app.state.notifier if request else None
    engine = VideoAnalysisEngine(settings=settings, db=db, notifier=notifier)

    def _run() -> None:
        engine.analyze_job(job_id=job_id, file_path=file_path, sample_fps=body.sample_fps, thresholds=thresholds)

    thread = threading.Thread(target=_run, daemon=True, name=f"analyze-{job_id}")
    thread.start()

    job.status = VideoJobStatus.PROCESSING
    job.progress_pct = 1.0
    db.save_video_job(job, file_path)
    return job


@video_router.get("", response_model=List[VideoJobInfo])
async def list_videos(db: Database = Depends(_get_db)) -> List[VideoJobInfo]:
    return db.list_video_jobs()


@video_router.get("/{job_id}", response_model=VideoJobInfo)
async def get_video_job(job_id: str, db: Database = Depends(_get_db)) -> VideoJobInfo:
    loaded = db.get_video_job(job_id)
    if not loaded:
        raise HTTPException(status_code=404, detail="Video job not found.")
    return loaded[0]


@video_router.get("/{job_id}/stream")
async def stream_uploaded_video(job_id: str, db: Database = Depends(_get_db)) -> FileResponse:
    """Serve uploaded video privately with HTTP Range support for timestamp seeking."""
    loaded = db.get_video_job(job_id)
    if not loaded:
        raise HTTPException(status_code=404, detail="Video job not found.")
    job, file_path = loaded
    path = Path(file_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Video file no longer exists on disk.")
    media_type, _ = mimetypes.guess_type(str(path))
    return FileResponse(path=str(path), media_type=media_type or "video/mp4", filename=job.filename)


@video_router.get("/{job_id}/observations", response_model=List[VideoFrameObservation])
async def get_video_observations(
    job_id: str, db: Database = Depends(_get_db)
) -> List[VideoFrameObservation]:
    loaded = db.get_video_job(job_id)
    if not loaded:
        raise HTTPException(status_code=404, detail="Video job not found.")
    return db.list_video_observations(job_id)


@video_router.post("/{job_id}/ask", response_model=VideoAskResponse)
async def ask_about_video(
    job_id: str,
    body: VideoAskRequest,
    db: Database = Depends(_get_db),
) -> VideoAskResponse:
    """Context-grounded AI question answering based on observed video events and pose telemetry."""
    loaded = db.get_video_job(job_id)
    if not loaded:
        raise HTTPException(status_code=404, detail="Video job not found.")
    job, _ = loaded
    if job.status != VideoJobStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Video analysis is not yet completed.",
        )
    events = db.list_video_events(job_id)
    observations = db.list_video_observations(job_id)
    qa = VideoQAEngine()
    return qa.answer(question=body.question, job=job, events=events, observations=observations)


@video_router.delete("/{job_id}", dependencies=[Depends(verify_api_key)])
async def delete_video_job(job_id: str, db: Database = Depends(_get_db)) -> dict:
    file_path = db.delete_video_job(job_id)
    if file_path is None:
        raise HTTPException(status_code=404, detail="Video job not found.")
    Path(file_path).unlink(missing_ok=True)
    return {"ok": True, "message": "Video and associated analysis deleted."}
