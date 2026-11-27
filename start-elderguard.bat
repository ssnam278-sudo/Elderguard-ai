@echo off
title ELDERGUARD AI Launcher
echo Starting ELDERGUARD AI Backend and Frontend...

start "ELDERGUARD Backend" cmd /k "cd /d C:\Users\Dell\.gemini\antigravity\scratch\elderguard-ai\backend && python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"
timeout /t 4 /nobreak >nul
start "ELDERGUARD Frontend" cmd /k "cd /d C:\Users\Dell\.gemini\antigravity\scratch\elderguard-ai\frontend && npm run dev"
timeout /t 3 /nobreak >nul
start http://localhost:5173
