import React from "react";
import { Activity, Camera, Play, Power, Radio, ShieldAlert, Video, VideoOff } from "lucide-react";
import { getLiveMjpegUrl } from "../services/api";
import type { DemoScenario, TelemetrySnapshot } from "../types/api";

interface LiveMonitorProps {
  telemetry: TelemetrySnapshot | null;
  wsConnected: boolean;
  onToggleCamera: (enabled: boolean) => void;
  onToggleDemo: (enabled: boolean) => void;
  onSelectScenario: (scenario: DemoScenario) => void;
}

const SCENARIOS: { id: DemoScenario; label: string; hint: string }[] = [
  { id: "normal_walk", label: "Normal Walk", hint: "Healthy gait" },
  { id: "calm_lying", label: "Calm Lying", hint: "No false positive" },
  { id: "sudden_fall", label: "Sudden Fall", hint: "Drop + immobility" },
  { id: "sos_gesture", label: "SOS Gesture", hint: "Raised hands" },
  { id: "zone_entry", label: "Danger Zone", hint: "Balcony / stairs" },
  { id: "prolonged_inactivity", label: "Inactivity", hint: "No movement" },
];

export const LiveMonitor: React.FC<LiveMonitorProps> = ({
  telemetry,
  wsConnected,
  onToggleCamera,
  onToggleDemo,
  onSelectScenario,
}) => {
  const cam = telemetry?.camera;
  const isDemo = telemetry?.demo_mode ?? true;
  const isCameraOff = cam?.status === "off";
  const isCameraLive = cam?.status === "live" || cam?.status === "reconnecting";
  const activeScenario = telemetry?.demo_scenario ?? "normal_walk";

  return (
    <section className="rounded-2xl border border-slate-800/80 bg-[#111827]/90 shadow-xl overflow-hidden">
      {/* Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 px-5 py-3.5">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-400">
            <Video className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-sm font-semibold tracking-wide text-slate-100">
              LIVE MONITORING FEED
            </h2>
            <p className="text-xs text-slate-400">
              {cam?.source || "Initializing stream..."} • {cam?.resolution || "640x480"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
              wsConnected
                ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                : "bg-amber-500/15 text-amber-300 border border-amber-500/30"
            }`}
          >
            <Radio className="h-3.5 w-3.5" />
            {wsConnected ? "Telemetry Live" : "Reconnecting"}
          </span>

          <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-800 px-2.5 py-1 font-mono text-xs text-slate-300">
            <Activity className="h-3.5 w-3.5 text-cyan-400" />
            {cam ? `${cam.fps.toFixed(1)} FPS` : "-- FPS"}
          </span>

          <button
            onClick={() => onToggleCamera(!isCameraLive)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition border ${
              isCameraLive
                ? "bg-rose-500/15 text-rose-300 border-rose-500/40 hover:bg-rose-500/25"
                : "bg-emerald-500/15 text-emerald-300 border-emerald-500/40 hover:bg-emerald-500/25"
            }`}
          >
            {isCameraLive ? (
              <>
                <VideoOff className="h-3.5 w-3.5" />
                Turn Webcam OFF
              </>
            ) : (
              <>
                <Power className="h-3.5 w-3.5" />
                Turn Webcam ON
              </>
            )}
          </button>

          <button
            onClick={() => onToggleDemo(!isDemo)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition border ${
              isDemo
                ? "bg-amber-500/20 text-amber-300 border-amber-500/40 hover:bg-amber-500/30"
                : "bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700"
            }`}
          >
            <Camera className="h-3.5 w-3.5" />
            {isDemo ? "Demo Mode ON" : isCameraOff ? "Start Demo Mode" : "Switch to Demo"}
          </button>
        </div>
      </div>

      {/* Video Canvas */}
      <div className="relative aspect-[4/3] w-full bg-[#070B14] flex items-center justify-center overflow-hidden">
        <img
          src={getLiveMjpegUrl()}
          alt="ElderGuard AI Annotated Live Stream"
          className="h-full w-full object-contain"
        />

        {/* Privacy-first badge */}
        <div className="absolute left-3 bottom-3 flex items-center gap-2 rounded-lg bg-slate-950/80 backdrop-blur px-3 py-1.5 text-[11px] text-slate-300 border border-slate-800">
          <ShieldAlert className="h-3.5 w-3.5 text-cyan-400" />
          <span>Local Privacy-First Processing • Skeleton & Zone Overlay</span>
        </div>
      </div>

      {/* Demo Scenario Bar */}
      <div className="border-t border-slate-800/80 bg-[#0B1120] px-4 py-3">
        <div className="flex items-center justify-between mb-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Play className="h-3 w-3 text-amber-400" />
            Interactive Demo Scenarios
          </span>
          <span className="text-[11px] text-slate-500">
            Exercises real temporal fall & gesture engine
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
          {SCENARIOS.map((s) => {
            const active = isDemo && activeScenario === s.id;
            return (
              <button
                key={s.id}
                onClick={() => onSelectScenario(s.id)}
                className={`rounded-xl border px-2.5 py-2 text-left transition ${
                  active
                    ? "border-cyan-400/70 bg-cyan-500/15 text-cyan-200 shadow-sm"
                    : "border-slate-800 bg-slate-900/60 text-slate-300 hover:border-slate-700 hover:bg-slate-800/70"
                }`}
              >
                <div className="text-xs font-semibold truncate">{s.label}</div>
                <div className="text-[10px] text-slate-400 truncate">{s.hint}</div>
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
};
