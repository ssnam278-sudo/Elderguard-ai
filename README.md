# ELDERGUARD AI

Real-time, privacy-first AI-powered elderly safety and fall-risk monitoring platform built with **YOLO11 Pose**, **ByteTrack**, **OpenCV**, **FastAPI**, and **React + TypeScript**.

> **Safety Notice**: ELDERGUARD AI detects *possible emergencies* for manual caregiver verification. It never claims medical certainty and must never substitute for emergency services or human supervision.

---

## Architecture Overview

```
elderguard-ai/
├── .env.example                    # Environment configuration template (secrets never hardcoded)
├── README.md                       # Setup, API docs, and live hackathon demo script
├── backend/
│   ├── requirements.txt            # Python dependencies
│   ├── app/
│   │   ├── main.py                 # FastAPI app & lifespan manager
│   │   ├── config.py               # Typed environment settings
│   │   ├── api/
│   │   │   ├── auth.py             # Optional X-API-Key / Bearer token protection
│   │   │   └── routes.py           # REST, MJPEG stream, and WebSocket telemetry endpoints
│   │   ├── models/
│   │   │   └── schemas.py          # Pydantic v2 models & enums
│   │   ├── notifications/
│   │   │   └── telegram.py         # Async Telegram Bot API notifier
│   │   ├── storage/
│   │   │   └── database.py         # Local SQLite persistence (events, zones, settings)
│   │   └── vision/
│   │       ├── pose_detector.py    # YOLO11 Pose + ByteTrack (with IoU fallback)
│   │       ├── temporal_analyzer.py# Multi-frame fall, inactivity, SOS, zone & wandering engine
│   │       ├── demo_simulator.py   # Synthetic 17-keypoint room simulator for Demo Mode
│   │       └── video_pipeline.py   # Non-blocking capture, inference, MJPEG & WS broadcaster
│   └── tests/
│       ├── test_temporal_analyzer.py
│       └── test_api.py
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── tailwind.config.js
    └── src/
        ├── App.tsx
        ├── types/api.ts
        ├── services/api.ts
        └── components/
            ├── LiveMonitor.tsx
            ├── TelemetryCharts.tsx
            ├── EventTimeline.tsx
            ├── SettingsModal.tsx
            └── EmergencyAlertModal.tsx
```

---

## Key Features & Temporal Fall-Detection Logic

- **Multi-Frame Temporal Fall Detection**: Evaluates torso angle, bounding-box aspect ratio, normalized hip/head downward velocity, and post-fall immobility across a sliding temporal window.
- **False-Positive Resistance**: A person calmly lying down or already resting horizontally is classified as `lying_rest` — **never** automatically flagged as a fall without a preceding rapid vertical drop and post-fall immobility.
- **Safety Detections**:
  - **Possible Fall** (`critical`)
  - **SOS Hand Gesture** (`critical` — raised wrists above shoulders/head held across N frames)
  - **Prolonged Inactivity** (`warning` — configurable inactivity timer)
  - **Unusual Posture** (`warning` — sustained hunched/leaning posture)
  - **Dangerous-Zone Entry** (`warning`/`critical` — configurable normalized rectangles)
  - **Wandering / Pacing** (`info` — elevated normalized path distance)
- **Privacy-First**: All video processing runs locally; snapshot saving (`ALLOW_SNAPSHOT_CAPTURE=false` by default) requires explicit caregiver consent.
- **Graceful Camera Recovery & Demo Mode**: Automatically falls back to the interactive 17-keypoint Demo Simulator when no webcam is attached.

---

## Installation & Setup

### 1. Environment Configuration
```bash
cp .env.example .env
# Edit .env to optionally configure TELEGRAM_ENABLED, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, and ELDERGUARD_API_KEY
```

### 2. Backend Setup (Python 3.12+)
```bash
cd backend
pip install -r requirements.txt
# Run backend server (downloads yolo11n-pose.pt automatically on first live webcam run)
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 3. Frontend Setup (Node 20+)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser.

---

## API Documentation

Interactive Swagger/OpenAPI docs are available at `http://localhost:8000/docs` when the backend is running.

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Camera health, model status, active persons, and telemetry |
| `GET` | `/api/stream/mjpeg` | Live MJPEG stream with skeleton, bbox, and zone overlays |
| `WS` | `/api/ws/telemetry` | Real-time JSON telemetry & alert stream |
| `GET` | `/api/events` | List stored safety events (filterable by severity/status) |
| `POST` | `/api/events/{id}/verify` | Caregiver verification (`confirmed`, `false_positive`, `resolved`) |
| `GET/POST/PUT/DELETE` | `/api/zones` | Manage restricted danger zones |
| `GET/PUT` | `/api/settings` | Read/update runtime thresholds and snapshot consent |
| `POST` | `/api/demo/scenario/{scenario}` | Switch Demo Mode scenario |
| `POST` | `/api/notifications/telegram/test` | Verify Telegram Bot configuration |

---

## Running Tests

```bash
cd backend
python -m pytest -v
```

---

## Step-by-Step Live Hackathon Demo Script (3 Minutes)

1. **Introduction & Privacy Architecture (30s)**:
   - Open the dashboard at `http://localhost:5173`. Highlight the dark navy caregiver UI, live FPS/camera health indicator, and local privacy-first processing badge (no cloud video upload, snapshot capture off by default).
2. **False-Positive Resistance — Calm Lying Down (40s)**:
   - Click **Calm Lying** in the Demo Scenarios bar (or lie down slowly in front of the webcam).
   - Point out that the skeleton turns amber with posture `LYING_REST` and **zero false fall alerts** are triggered because there was no sudden vertical drop.
3. **Sudden Fall + Emergency Verification Modal (45s)**:
   - Click **Sudden Fall**. Watch the person transition rapidly downward and remain immobile.
   - The **Emergency Alert Modal** pops up with confidence score, timestamp, and safety disclaimer. Click **Confirm Emergency** (or **Mark False Positive**) to demonstrate human-in-the-loop verification.
4. **SOS Gesture & Restricted Zone Entry (40s)**:
   - Click **SOS Gesture** to trigger a raised-hand distress alert, then **Danger Zone** to show real-time entry into the configured `Balcony / Stairwell Edge` zone.
5. **Caregiver Controls & Telegram Integration (25s)**:
   - Open **Settings & Zones**, adjust the Inactivity Timer, show the Telegram test button, and close with the safety disclaimer.
