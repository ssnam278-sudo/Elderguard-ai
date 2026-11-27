import React, { useState } from "react";
import { CheckCircle2, Clock, ShieldAlert, Trash2, XCircle } from "lucide-react";
import type { AlertSeverity, SafetyEvent, VerificationStatus } from "../types/api";

interface EventTimelineProps {
  events: SafetyEvent[];
  onVerify: (eventId: string, status: VerificationStatus) => void;
  onClear: () => void;
}

const SEVERITY_BADGE: Record<AlertSeverity, string> = {
  critical: "bg-rose-500/15 text-rose-300 border-rose-500/40",
  warning: "bg-amber-500/15 text-amber-300 border-amber-500/40",
  info: "bg-cyan-500/15 text-cyan-300 border-cyan-500/40",
};

const STATUS_BADGE: Record<VerificationStatus, string> = {
  pending: "bg-slate-800 text-slate-300",
  confirmed: "bg-rose-500/20 text-rose-200",
  false_positive: "bg-emerald-500/20 text-emerald-200",
  resolved: "bg-cyan-500/20 text-cyan-200",
};

export const EventTimeline: React.FC<EventTimelineProps> = ({ events, onVerify, onClear }) => {
  const [filter, setFilter] = useState<AlertSeverity | "all">("all");

  const filtered = filter === "all" ? events : events.filter((e) => e.severity === filter);

  return (
    <section className="rounded-2xl border border-slate-800/80 bg-[#111827]/90 shadow-xl flex flex-col h-full">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 px-5 py-3.5">
        <div className="flex items-center gap-2">
          <Clock className="h-4 w-4 text-cyan-400" />
          <h3 className="text-sm font-semibold tracking-wide text-slate-100">
            EVENT TIMELINE ({filtered.length})
          </h3>
        </div>

        <div className="flex items-center gap-1.5">
          {(["all", "critical", "warning", "info"] as const).map((sev) => (
            <button
              key={sev}
              onClick={() => setFilter(sev)}
              className={`rounded-lg px-2.5 py-1 text-[11px] font-medium capitalize transition ${
                filter === sev
                  ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                  : "bg-slate-900 text-slate-400 hover:text-slate-200"
              }`}
            >
              {sev}
            </button>
          ))}
          {events.length > 0 && (
            <button
              onClick={onClear}
              title="Clear event history"
              className="ml-1 rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-rose-400 transition"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-3 max-h-[560px]">
        {filtered.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-xs text-slate-500">
            No safety events recorded for this filter.
          </div>
        ) : (
          filtered.map((evt) => (
            <div
              key={evt.id}
              className="rounded-xl border border-slate-800 bg-[#0B1120] p-3.5 space-y-2.5 transition hover:border-slate-700"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ShieldAlert
                    className={`h-4 w-4 shrink-0 ${
                      evt.severity === "critical"
                        ? "text-rose-400"
                        : evt.severity === "warning"
                        ? "text-amber-400"
                        : "text-cyan-400"
                    }`}
                  />
                  <span className="text-xs font-semibold text-slate-100">{evt.title}</span>
                </div>
                <span
                  className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${
                    SEVERITY_BADGE[evt.severity]
                  }`}
                >
                  {evt.severity}
                </span>
              </div>

              <p className="text-xs text-slate-400 leading-relaxed">{evt.description}</p>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-slate-800/70">
                <div className="flex items-center gap-2 text-[11px] text-slate-500 font-mono">
                  <span>{new Date(evt.timestamp).toLocaleTimeString()}</span>
                  <span>•</span>
                  <span>{Math.round(evt.confidence * 100)}% conf</span>
                  <span className={`rounded px-1.5 py-0.5 font-sans text-[10px] ${STATUS_BADGE[evt.verification_status]}`}>
                    {evt.verification_status.replace("_", " ")}
                  </span>
                </div>

                {evt.verification_status === "pending" && (
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => onVerify(evt.id, "confirmed")}
                      className="inline-flex items-center gap-1 rounded-md bg-rose-500/15 px-2 py-1 text-[11px] font-medium text-rose-300 hover:bg-rose-500/25"
                    >
                      <CheckCircle2 className="h-3 w-3" /> Confirm
                    </button>
                    <button
                      onClick={() => onVerify(evt.id, "false_positive")}
                      className="inline-flex items-center gap-1 rounded-md bg-slate-800 px-2 py-1 text-[11px] font-medium text-slate-300 hover:bg-slate-700"
                    >
                      <XCircle className="h-3 w-3" /> False Alarm
                    </button>
                  </div>
                )}
              </div>
            </div>
          ))
        )}
      </div>
    </section>
  );
};
