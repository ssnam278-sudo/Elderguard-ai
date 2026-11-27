import React from "react";
import { AlertOctagon, CheckCircle2, PhoneCall, XCircle } from "lucide-react";
import type { SafetyEvent, VerificationStatus } from "../types/api";

interface EmergencyAlertModalProps {
  alert: SafetyEvent | null;
  onVerify: (eventId: string, status: VerificationStatus) => void;
  onDismiss: () => void;
}

export const EmergencyAlertModal: React.FC<EmergencyAlertModalProps> = ({
  alert,
  onVerify,
  onDismiss,
}) => {
  if (!alert) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4">
      <div className="w-full max-w-lg rounded-2xl border-2 border-rose-500/70 bg-[#111827] p-6 shadow-2xl animate-pulse-ring space-y-4">
        <div className="flex items-start gap-3">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-rose-500/20 text-rose-400">
            <AlertOctagon className="h-6 w-6" />
          </div>
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-rose-400">
              Possible Emergency — Caregiver Verification Required
            </div>
            <h2 className="mt-0.5 text-lg font-bold text-slate-100">{alert.title}</h2>
            <p className="mt-1 text-xs text-slate-400 font-mono">
              {new Date(alert.timestamp).toLocaleString()} • Confidence{" "}
              {Math.round(alert.confidence * 100)}%
            </p>
          </div>
        </div>

        <p className="rounded-xl border border-slate-800 bg-[#0B1120] p-3.5 text-sm text-slate-200">
          {alert.description}
        </p>

        <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200 flex items-start gap-2">
          <PhoneCall className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
          <span>{alert.disclaimer}</span>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2.5 pt-2">
          <button
            onClick={onDismiss}
            className="rounded-xl border border-slate-700 px-3.5 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
          >
            Snooze
          </button>
          <button
            onClick={() => onVerify(alert.id, "false_positive")}
            className="inline-flex items-center gap-1.5 rounded-xl bg-slate-800 px-3.5 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-700"
          >
            <XCircle className="h-4 w-4 text-emerald-400" /> Mark False Positive
          </button>
          <button
            onClick={() => onVerify(alert.id, "confirmed")}
            className="inline-flex items-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-500"
          >
            <CheckCircle2 className="h-4 w-4" /> Confirm Emergency
          </button>
        </div>
      </div>
    </div>
  );
};
