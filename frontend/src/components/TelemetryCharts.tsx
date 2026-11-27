import React from "react";
import { Activity, AlertTriangle, Clock, UserCheck } from "lucide-react";
import type { PersonTelemetry } from "../types/api";

export interface TelemetryPoint {
  risk: number;
  motion: number;
}

interface TelemetryChartsProps {
  persons: PersonTelemetry[];
  history: TelemetryPoint[];
}

export const TelemetryCharts: React.FC<TelemetryChartsProps> = ({ persons, history }) => {
  const buildPolyline = (values: number[], maxVal: number) => {
    if (values.length < 2) return "0,60 300,60";
    return values
      .map((v, i) => {
        const x = (i / Math.max(values.length - 1, 1)) * 300;
        const clamped = Math.min(1, Math.max(0, v / maxVal));
        const y = 64 - clamped * 56;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  };

  const riskLine = buildPolyline(
    history.map((h) => h.risk),
    1.0
  );
  const motionLine = buildPolyline(
    history.map((h) => h.motion),
    0.15
  );

  return (
    <section className="rounded-2xl border border-slate-800/80 bg-[#111827]/90 p-5 shadow-xl space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold tracking-wide text-slate-100 flex items-center gap-2">
          <Activity className="h-4 w-4 text-cyan-400" />
          REAL-TIME BIOMECHANICAL TELEMETRY
        </h3>
        <div className="flex items-center gap-4 text-[11px]">
          <span className="flex items-center gap-1.5 text-rose-400">
            <span className="h-2 w-2 rounded-full bg-rose-400" /> Fall Risk
          </span>
          <span className="flex items-center gap-1.5 text-cyan-400">
            <span className="h-2 w-2 rounded-full bg-cyan-400" /> Motion Energy
          </span>
        </div>
      </div>

      {/* Sparkline Chart */}
      <div className="rounded-xl border border-slate-800/80 bg-[#0B1120] p-3">
        <svg viewBox="0 0 300 70" className="h-24 w-full overflow-visible">
          <line x1="0" y1="16" x2="300" y2="16" stroke="#1E293B" strokeDasharray="3 3" />
          <line x1="0" y1="40" x2="300" y2="40" stroke="#1E293B" strokeDasharray="3 3" />
          <line x1="0" y1="64" x2="300" y2="64" stroke="#1E293B" />
          <polyline
            fill="none"
            stroke="#22D3EE"
            strokeWidth="2"
            strokeLinecap="round"
            points={motionLine}
          />
          <polyline
            fill="none"
            stroke="#FB7185"
            strokeWidth="2.2"
            strokeLinecap="round"
            points={riskLine}
          />
        </svg>
      </div>

      {/* Tracked Persons */}
      <div className="space-y-2.5">
        {persons.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-800 p-4 text-center text-xs text-slate-500">
            No person currently detected in frame.
          </div>
        ) : (
          persons.map((p) => (
            <div
              key={p.person_id}
              className="grid grid-cols-2 sm:grid-cols-4 gap-3 rounded-xl border border-slate-800 bg-[#0B1120] p-3.5"
            >
              <div>
                <div className="text-[11px] text-slate-400 flex items-center gap-1">
                  <UserCheck className="h-3 w-3 text-emerald-400" /> Tracked ID #{p.person_id}
                </div>
                <div className="mt-0.5 text-sm font-semibold uppercase text-slate-100">
                  {p.posture.replace("_", " ")}
                </div>
              </div>

              <div>
                <div className="text-[11px] text-slate-400">Torso Angle</div>
                <div className="mt-0.5 font-mono text-sm font-semibold text-slate-200">
                  {p.torso_angle_deg.toFixed(1)}°
                </div>
              </div>

              <div>
                <div className="text-[11px] text-slate-400 flex items-center gap-1">
                  <Clock className="h-3 w-3 text-amber-400" /> Inactivity
                </div>
                <div className="mt-0.5 font-mono text-sm font-semibold text-slate-200">
                  {p.inactivity_sec.toFixed(1)}s
                </div>
              </div>

              <div>
                <div className="text-[11px] text-slate-400 flex items-center gap-1">
                  <AlertTriangle className="h-3 w-3 text-rose-400" /> Fall Risk
                </div>
                <div
                  className={`mt-0.5 font-mono text-sm font-semibold ${
                    p.fall_risk_score >= 0.7
                      ? "text-rose-400"
                      : p.fall_risk_score >= 0.4
                      ? "text-amber-400"
                      : "text-emerald-400"
                  }`}
                >
                  {Math.round(p.fall_risk_score * 100)}%
                </div>
              </div>
            </div>
          ))
        )}
      </div>
    </section>
  );
};
