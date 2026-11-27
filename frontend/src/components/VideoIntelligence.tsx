import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Bot,
  Clock,
  Eye,
  FileVideo,
  Film,
  Loader2,
  Play,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { api } from "../services/api";
import { playCollapseAlarm } from "../utils/alertSound";
import type {
  RiskLevel,
  TimestampCitation,
  VideoActivityEvent,
  VideoFrameObservation,
  VideoJobInfo,
} from "../types/api";

const COCO_PAIRS: [number, number][] = [
  [0, 1], [0, 2], [1, 3], [2, 4],
  [5, 6], [5, 7], [7, 9], [6, 8], [8, 10],
  [5, 11], [6, 12], [11, 12],
  [11, 13], [13, 15], [12, 14], [14, 16],
];

interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  citations?: TimestampCitation[];
}

function formatTime(sec: number): string {
  const total = Math.max(0, Math.round(sec));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

const RISK_COLORS: Record<RiskLevel, string> = {
  critical: "bg-rose-500/20 text-rose-300 border-rose-500/40",
  high: "bg-orange-500/20 text-orange-300 border-orange-500/40",
  medium: "bg-amber-500/20 text-amber-300 border-amber-500/40",
  low: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
};

const QUICK_QUESTIONS = [
  "Did the elderly person fall?",
  "Summarize the entire video",
  "Describe the events in chronological order",
  "How long was the person inactive?",
  "How many people are visible?",
  "Is there any potentially dangerous activity?",
];

export const VideoIntelligence: React.FC = () => {
  const [job, setJob] = useState<VideoJobInfo | null>(null);
  const [observations, setObservations] = useState<VideoFrameObservation[]>([]);
  const [uploadPct, setUploadPct] = useState<number | null>(null);
  const [sampleFps, setSampleFps] = useState<number>(30);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);

  const [showOverlay, setShowOverlay] = useState(true);
  const [playbackRate, setPlaybackRate] = useState(1);
  const [riskFilter, setRiskFilter] = useState<RiskLevel | "all">("all");
  const [currentTime, setCurrentTime] = useState(0);

  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [chat, setChat] = useState<ChatMessage[]>([
    {
      role: "assistant",
      text: "Upload and analyze a video, then ask me anything about detected activities, fall timestamps, inactivity, or safety concerns.",
    },
  ]);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  // Load most recent job if any
  useEffect(() => {
    api
      .listVideos()
      .then((list) => {
        if (list.length > 0) {
          setJob(list[0]);
          if (list[0].status === "completed") {
            api.getVideoObservations(list[0].id).then(setObservations).catch(() => {});
          }
        }
      })
      .catch(() => {});
  }, []);

  // Poll processing job
  useEffect(() => {
    if (!job || (job.status !== "processing" && job.status !== "queued")) return;
    if (job.status === "queued") return;

    const timer = window.setInterval(async () => {
      try {
        const updated = await api.getVideoJob(job.id);
        setJob(updated);
        if (updated.status === "completed") {
          const obs = await api.getVideoObservations(updated.id);
          setObservations(obs);
          window.clearInterval(timer);
        } else if (updated.status === "failed") {
          setErrorMsg(updated.error_message || "Video analysis failed.");
          window.clearInterval(timer);
        }
      } catch {
        // ignore transient poll error
      }
    }, 800);
    return () => window.clearInterval(timer);
  }, [job?.id, job?.status]);

  // Render skeleton + bbox overlay on canvas synced to video at 60Hz (every ~16ms)
  useEffect(() => {
    let rafId = 0;

    const drawOverlay = () => {
      const canvas = canvasRef.current;
      const video = videoRef.current;
      if (!canvas || !video) return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      const t = video.currentTime;
      setCurrentTime(t);
      ctx.clearRect(0, 0, canvas.width, canvas.height);

      if (showOverlay && observations.length > 0) {
        let nearest = observations[0];
        let bestDiff = Math.abs(nearest.timestamp_sec - t);
        for (const obs of observations) {
          const d = Math.abs(obs.timestamp_sec - t);
          if (d < bestDiff) {
            bestDiff = d;
            nearest = obs;
          }
        }
        if (bestDiff <= 1.0) {
          const w = canvas.width;
          const h = canvas.height;

          for (const p of nearest.persons) {
            const [x1n, y1n, x2n, y2n] = p.bbox_norm;
            const x1 = x1n * w;
            const y1 = y1n * h;
            const bw = (x2n - x1n) * w;
            const bh = (y2n - y1n) * h;

            const color =
              p.fall_risk_score >= 0.7 || p.posture === "collapsed"
                ? "#EF4444"
                : p.fall_risk_score >= 0.4 || p.posture === "lying_rest"
                ? "#F59E0B"
                : "#10B981";

            if (!video.paused && (p.posture === "collapsed" || p.fall_risk_score >= 0.85)) {
              playCollapseAlarm(false, 3000);
            }

            ctx.strokeStyle = color;
            ctx.lineWidth = 2;
            ctx.strokeRect(x1, y1, bw, bh);

            ctx.strokeStyle = "#38BDF8";
            ctx.lineWidth = 2;
            for (const [i, j] of COCO_PAIRS) {
              const k1 = p.keypoints_norm[i];
              const k2 = p.keypoints_norm[j];
              if (k1 && k2 && k1[2] > 0.25 && k2[2] > 0.25) {
                ctx.beginPath();
                ctx.moveTo(k1[0] * w, k1[1] * h);
                ctx.lineTo(k2[0] * w, k2[1] * h);
                ctx.stroke();
              }
            }

            ctx.fillStyle = color;
            for (const kp of p.keypoints_norm) {
              if (kp[2] > 0.25) {
                ctx.beginPath();
                ctx.arc(kp[0] * w, kp[1] * h, 3.5, 0, Math.PI * 2);
                ctx.fill();
              }
            }

            const label = `ID #${p.person_id} • ${p.posture.toUpperCase()} (${Math.round(
              p.fall_risk_score * 100
            )}%)`;
            ctx.fillStyle = color;
            ctx.fillRect(x1, Math.max(0, y1 - 20), Math.min(220, label.length * 7 + 10), 20);
            ctx.fillStyle = "#FFFFFF";
            ctx.font = "11px Inter, sans-serif";
            ctx.fillText(label, x1 + 5, Math.max(14, y1 - 6));
          }
        }
      }

      if (!video.paused && !video.ended) {
        rafId = window.requestAnimationFrame(drawOverlay);
      }
    };

    drawOverlay();
    const video = videoRef.current;
    const onPlay = () => {
      rafId = window.requestAnimationFrame(drawOverlay);
    };
    const onSeeked = () => drawOverlay();
    video?.addEventListener("play", onPlay);
    video?.addEventListener("seeked", onSeeked);

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      video?.removeEventListener("play", onPlay);
      video?.removeEventListener("seeked", onSeeked);
    };
  }, [currentTime, showOverlay, observations]);

  const handleFile = async (file: File) => {
    setErrorMsg(null);
    setObservations([]);
    setUploadPct(0);
    try {
      const uploaded = await api.uploadVideo(file, (pct) => setUploadPct(pct));
      setJob(uploaded);
      setUploadPct(null);
      setChat([
        {
          role: "assistant",
          text: `Uploaded "${uploaded.filename}" (${formatTime(uploaded.duration_sec)}, ${uploaded.width}x${uploaded.height}). Click "Run AI Video Analysis" to process frames.`,
        },
      ]);
    } catch (err) {
      setUploadPct(null);
      setErrorMsg(err instanceof Error ? err.message : "Upload failed.");
    }
  };

  const handleAnalyze = async () => {
    if (!job) return;
    setErrorMsg(null);
    try {
      const started = await api.startVideoAnalysis(job.id, sampleFps);
      setJob(started);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to start analysis.");
    }
  };

  const handleClear = async () => {
    if (job) {
      await api.deleteVideoJob(job.id).catch(() => {});
    }
    setJob(null);
    setObservations([]);
    setErrorMsg(null);
    setChat([
      {
        role: "assistant",
        text: "Cleared previous video. Upload a new MP4, MOV, AVI, or MKV file to begin.",
      },
    ]);
  };

  const jumpToTimestamp = (sec: number) => {
    const video = videoRef.current;
    if (!video) return;
    video.currentTime = Math.max(0, sec);
    video.play().catch(() => {});
  };

  const handleAsk = async (qText: string) => {
    if (!job || job.status !== "completed" || !qText.trim()) return;
    const trimmed = qText.trim();
    setQuestion("");
    setChat((prev) => [...prev, { role: "user", text: trimmed }]);
    setAsking(true);
    try {
      const res = await api.askAboutVideo(job.id, trimmed);
      setChat((prev) => [
        ...prev,
        { role: "assistant", text: res.answer, citations: res.citations },
      ]);
    } catch (err) {
      setChat((prev) => [
        ...prev,
        {
          role: "assistant",
          text: err instanceof Error ? err.message : "Could not answer question.",
        },
      ]);
    } finally {
      setAsking(false);
    }
  };

  const filteredEvents: VideoActivityEvent[] =
    job?.events.filter((e) => riskFilter === "all" || e.risk_level === riskFilter) || [];

  return (
    <div className="space-y-6">
      {errorMsg && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200 flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-rose-400 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Main Grid: Upload/Player (Left 8 cols) + Ask AI Chat (Right 4 cols) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <div className="xl:col-span-8 space-y-5">
          {/* Upload Dropzone when no job */}
          {!job ? (
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                const f = e.dataTransfer.files?.[0];
                if (f) handleFile(f);
              }}
              className={`rounded-2xl border-2 border-dashed p-10 text-center transition ${
                dragActive
                  ? "border-cyan-400 bg-cyan-500/10"
                  : "border-slate-700 bg-[#111827]/90 hover:border-slate-600"
              }`}
            >
              <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-cyan-500/15 text-cyan-400 mb-4">
                <UploadCloud className="h-7 w-7" />
              </div>
              <h2 className="text-base font-semibold text-slate-100">
                Upload Elderly Care Video for AI Intelligence
              </h2>
              <p className="mt-1 text-xs text-slate-400">
                Drag & drop MP4, MOV, AVI, or MKV here, or browse local files. Processed privately on-device.
              </p>

              <input
                ref={fileInputRef}
                type="file"
                accept=".mp4,.mov,.avi,.mkv,video/*"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleFile(f);
                }}
              />

              <button
                onClick={() => fileInputRef.current?.click()}
                className="mt-5 inline-flex items-center gap-2 rounded-xl bg-cyan-500 px-5 py-2.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400 transition"
              >
                <FileVideo className="h-4 w-4" /> Browse Video File
              </button>

              {uploadPct !== null && (
                <div className="mt-6 max-w-md mx-auto">
                  <div className="flex justify-between text-[11px] text-slate-300 mb-1">
                    <span>Uploading video...</span>
                    <span>{uploadPct}%</span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
                    <div
                      className="h-full bg-cyan-400 transition-all"
                      style={{ width: `${uploadPct}%` }}
                    />
                  </div>
                </div>
              )}
            </div>
          ) : (
            /* Interactive Video Player + Controls */
            <section className="rounded-2xl border border-slate-800/80 bg-[#111827]/90 shadow-xl overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 px-5 py-3.5">
                <div className="flex items-center gap-3">
                  <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-400">
                    <Film className="h-5 w-5" />
                  </div>
                  <div>
                    <h2 className="text-sm font-semibold text-slate-100 truncate max-w-[260px]">
                      {job.filename}
                    </h2>
                    <p className="text-[11px] text-slate-400 font-mono">
                      {formatBytes(job.file_size_bytes)} • {formatTime(job.duration_sec)} •{" "}
                      {job.width}x{job.height} @ {job.fps} FPS
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <label className="flex items-center gap-1.5 text-[11px] text-slate-300 bg-slate-900 border border-slate-800 rounded-lg px-2.5 py-1.5">
                    Sample FPS
                    <select
                      value={sampleFps}
                      onChange={(e) => setSampleFps(Number(e.target.value))}
                      disabled={job.status === "processing"}
                      className="bg-transparent text-cyan-300 font-mono focus:outline-none"
                    >
                      <option value={30}>Every Frame (30 FPS)</option>
                      <option value={15}>15 FPS</option>
                      <option value={8}>8 FPS</option>
                      <option value={4}>4 FPS</option>
                    </select>
                  </label>

                  <button
                    onClick={handleAnalyze}
                    disabled={job.status === "processing"}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50 transition"
                  >
                    {job.status === "processing" ? (
                      <>
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        Analyzing {Math.round(job.progress_pct)}%
                      </>
                    ) : (
                      <>
                        <Play className="h-3.5 w-3.5" />
                        {job.status === "completed" ? "Re-Analyze" : "Run AI Video Analysis"}
                      </>
                    )}
                  </button>

                  <button
                    onClick={handleClear}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-700"
                  >
                    <Trash2 className="h-3.5 w-3.5 text-rose-400" /> Clear
                  </button>
                </div>
              </div>

              {/* Processing Progress Bar */}
              {job.status === "processing" && (
                <div className="bg-[#0B1120] px-5 py-2.5 border-b border-slate-800">
                  <div className="flex justify-between text-[11px] text-cyan-300 mb-1">
                    <span>Running YOLO11 Pose + ByteTrack + Temporal Activity Engine...</span>
                    <span className="font-mono">{Math.round(job.progress_pct)}%</span>
                  </div>
                  <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-cyan-400 to-emerald-400 transition-all"
                      style={{ width: `${job.progress_pct}%` }}
                    />
                  </div>
                </div>
              )}

              {/* Video + Canvas Overlay */}
              <div className="relative bg-black aspect-video w-full flex items-center justify-center">
                <video
                  ref={videoRef}
                  src={api.getVideoStreamUrl(job.id)}
                  controls
                  onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
                  className="h-full w-full object-contain"
                />
                <canvas
                  ref={canvasRef}
                  width={640}
                  height={360}
                  className="pointer-events-none absolute inset-0 h-full w-full object-contain"
                />
              </div>

              {/* Event Timeline Markers & Playback Controls */}
              <div className="bg-[#0B1120] px-5 py-3.5 border-t border-slate-800 space-y-3">
                {job.duration_sec > 0 && job.events.length > 0 && (
                  <div>
                    <div className="text-[11px] text-slate-400 mb-1.5 flex justify-between">
                      <span>Detected Event Markers (click to jump)</span>
                      <span className="font-mono">{formatTime(currentTime)} / {formatTime(job.duration_sec)}</span>
                    </div>
                    <div className="relative h-4 rounded-full bg-slate-800/90 overflow-hidden">
                      <div
                        className="absolute top-0 bottom-0 left-0 bg-cyan-500/20"
                        style={{ width: `${Math.min(100, (currentTime / job.duration_sec) * 100)}%` }}
                      />
                      {job.events.map((ev) => {
                        const left = Math.min(98, (ev.timestamp_sec / job.duration_sec) * 100);
                        const dotColor =
                          ev.risk_level === "critical"
                            ? "bg-rose-500"
                            : ev.risk_level === "high"
                            ? "bg-orange-400"
                            : ev.risk_level === "medium"
                            ? "bg-amber-400"
                            : "bg-cyan-400";
                        return (
                          <button
                            key={ev.id}
                            onClick={() => jumpToTimestamp(ev.timestamp_sec)}
                            title={`${formatTime(ev.timestamp_sec)} — ${ev.description}`}
                            style={{ left: `${left}%` }}
                            className={`absolute top-1 h-2 w-2 -translate-x-1/2 rounded-full ${dotColor} hover:scale-150 transition`}
                          />
                        );
                      })}
                    </div>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-3">
                  <button
                    onClick={() => setShowOverlay((v) => !v)}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium border transition ${
                      showOverlay
                        ? "border-cyan-500/40 bg-cyan-500/15 text-cyan-200"
                        : "border-slate-700 bg-slate-900 text-slate-400"
                    }`}
                  >
                    <Eye className="h-3.5 w-3.5" />
                    {showOverlay ? "Skeleton & BBox Overlay ON" : "Overlay OFF"}
                  </button>

                  <div className="flex items-center gap-1.5 text-xs">
                    <span className="text-slate-400 mr-1">Speed:</span>
                    {[0.5, 1, 1.5, 2].map((spd) => (
                      <button
                        key={spd}
                        onClick={() => {
                          setPlaybackRate(spd);
                          if (videoRef.current) videoRef.current.playbackRate = spd;
                        }}
                        className={`rounded-md px-2 py-1 font-mono text-[11px] ${
                          playbackRate === spd
                            ? "bg-cyan-500/20 text-cyan-300 border border-cyan-500/40"
                            : "bg-slate-900 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {spd}x
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </section>
          )}
        </div>

        {/* Right Panel: Ask AI About The Video */}
        <section className="xl:col-span-4 rounded-2xl border border-slate-800/80 bg-[#111827]/90 shadow-xl flex flex-col h-[560px]">
          <div className="border-b border-slate-800/80 px-5 py-3.5 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Bot className="h-4 w-4 text-cyan-400" />
              <h3 className="text-sm font-semibold text-slate-100">ASK AI ABOUT THE VIDEO</h3>
            </div>
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
              <ShieldCheck className="h-3 w-3" /> Evidence-Grounded
            </span>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            {chat.map((msg, idx) => (
              <div
                key={idx}
                className={`rounded-xl p-3 text-xs leading-relaxed ${
                  msg.role === "user"
                    ? "ml-6 bg-cyan-500/15 border border-cyan-500/30 text-slate-100"
                    : "mr-4 bg-[#0B1120] border border-slate-800 text-slate-200"
                }`}
              >
                <div>{msg.text}</div>
                {msg.citations && msg.citations.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {msg.citations.map((c, ci) => (
                      <button
                        key={ci}
                        onClick={() => jumpToTimestamp(c.timestamp_sec)}
                        className="inline-flex items-center gap-1 rounded-md bg-cyan-500/20 px-2 py-0.5 font-mono text-[11px] text-cyan-300 hover:bg-cyan-500/30 transition"
                      >
                        <Clock className="h-3 w-3" /> {c.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {asking && (
              <div className="text-xs text-slate-400 flex items-center gap-2 px-2">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-400" />
                Retrieving video evidence...
              </div>
            )}
          </div>

          {/* Quick Question Chips */}
          <div className="border-t border-slate-800/80 px-3 py-2 flex flex-wrap gap-1.5 bg-[#0B1120]">
            {QUICK_QUESTIONS.slice(0, 4).map((q) => (
              <button
                key={q}
                disabled={!job || job.status !== "completed"}
                onClick={() => handleAsk(q)}
                className="rounded-lg border border-slate-800 bg-slate-900/80 px-2 py-1 text-[10px] text-slate-300 hover:border-cyan-500/40 hover:text-cyan-200 disabled:opacity-40 transition"
              >
                {q}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleAsk(question);
            }}
            className="border-t border-slate-800/80 p-3 flex items-center gap-2"
          >
            <input
              type="text"
              placeholder={
                job?.status === "completed"
                  ? "Ask about falls, timestamps, inactivity..."
                  : "Analyze a video first to ask questions..."
              }
              disabled={!job || job.status !== "completed" || asking}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              className="flex-1 rounded-xl border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none disabled:opacity-50"
            />
            <button
              type="submit"
              disabled={!job || job.status !== "completed" || asking || !question.trim()}
              className="rounded-xl bg-cyan-500 p-2 text-slate-950 hover:bg-cyan-400 disabled:opacity-40 transition"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        </section>
      </div>

      {/* Bottom Section: Video Event Timeline & AI Safety Summary */}
      {job && job.status === "completed" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Chronological Timeline */}
          <section className="lg:col-span-6 rounded-2xl border border-slate-800/80 bg-[#111827]/90 p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <Clock className="h-4 w-4 text-cyan-400" />
                CHRONOLOGICAL VIDEO TIMELINE ({filteredEvents.length})
              </h3>
              <div className="flex items-center gap-1">
                {(["all", "critical", "high", "medium", "low"] as const).map((r) => (
                  <button
                    key={r}
                    onClick={() => setRiskFilter(r)}
                    className={`rounded-md px-2 py-0.5 text-[10px] capitalize ${
                      riskFilter === r
                        ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                        : "bg-slate-900 text-slate-400"
                    }`}
                  >
                    {r}
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-2 max-h-[340px] overflow-y-auto pr-1">
              {filteredEvents.map((ev) => (
                <button
                  key={ev.id}
                  onClick={() => jumpToTimestamp(ev.timestamp_sec)}
                  className="w-full text-left rounded-xl border border-slate-800 bg-[#0B1120] p-3 hover:border-cyan-500/50 transition flex items-start justify-between gap-3"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-cyan-300">
                        {formatTime(ev.timestamp_sec)}
                      </span>
                      <span className="text-xs font-semibold text-slate-100 capitalize">
                        {ev.activity.replace("_", " ")}
                      </span>
                    </div>
                    <p className="text-xs text-slate-400">{ev.description}</p>
                  </div>
                  <span
                    className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${
                      RISK_COLORS[ev.risk_level]
                    }`}
                  >
                    {ev.risk_level}
                  </span>
                </button>
              ))}
            </div>
          </section>

          {/* AI Video Summary Report */}
          {job.summary && (
            <section className="lg:col-span-6 rounded-2xl border border-slate-800/80 bg-[#111827]/90 p-5 space-y-4">
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-amber-400" />
                AI SAFETY & ACTIVITY REPORT
              </h3>

              <p className="rounded-xl border border-slate-800 bg-[#0B1120] p-3.5 text-xs text-slate-200 leading-relaxed">
                {job.summary.overall_summary}
              </p>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                <div className="rounded-xl border border-slate-800 bg-[#0B1120] p-3 space-y-1.5">
                  <div className="font-semibold text-emerald-300 text-[11px] uppercase">
                    Observed Facts
                  </div>
                  <ul className="list-disc list-inside text-slate-300 space-y-1">
                    {job.summary.observed_facts.map((f, i) => (
                      <li key={i}>{f}</li>
                    ))}
                  </ul>
                </div>

                <div className="rounded-xl border border-slate-800 bg-[#0B1120] p-3 space-y-1.5">
                  <div className="font-semibold text-amber-300 text-[11px] uppercase">
                    Uncertain Interpretations
                  </div>
                  <ul className="list-disc list-inside text-slate-400 space-y-1">
                    {job.summary.uncertain_interpretations.map((u, i) => (
                      <li key={i}>{u}</li>
                    ))}
                  </ul>
                </div>
              </div>

              {job.summary.safety_concerns.length > 0 && (
                <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200 space-y-1">
                  <div className="font-semibold uppercase text-[11px]">Safety Concerns</div>
                  {job.summary.safety_concerns.map((s, i) => (
                    <div key={i}>• {s}</div>
                  ))}
                </div>
              )}

              <div className="rounded-xl border border-slate-800 bg-[#0B1120] p-3 text-xs text-slate-300 space-y-1">
                <div className="font-semibold text-cyan-300 uppercase text-[11px]">
                  Caregiver Recommendations
                </div>
                {job.summary.recommendations.map((r, i) => (
                  <div key={i}>• {r}</div>
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
};
