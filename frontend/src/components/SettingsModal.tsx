import React, { useEffect, useState } from "react";
import { Bell, Lock, Plus, Settings, Trash2, X } from "lucide-react";
import { api } from "../services/api";
import type { AlertSeverity, RestrictedZone, RuntimeThresholds } from "../types/api";

interface SettingsModalProps {
  open: boolean;
  thresholds: RuntimeThresholds;
  zones: RestrictedZone[];
  onClose: () => void;
  onSaveThresholds: (t: RuntimeThresholds) => Promise<void>;
  onCreateZone: (z: Omit<RestrictedZone, "id">) => Promise<void>;
  onDeleteZone: (id: string) => Promise<void>;
  onTestTelegram: () => Promise<string>;
}

export const SettingsModal: React.FC<SettingsModalProps> = ({
  open,
  thresholds,
  zones,
  onClose,
  onSaveThresholds,
  onCreateZone,
  onDeleteZone,
  onTestTelegram,
}) => {
  const [form, setForm] = useState<RuntimeThresholds>(thresholds);
  const [apiKey, setApiKey] = useState<string>(localStorage.getItem("elderguard_api_key") || "");
  const [zoneName, setZoneName] = useState("");
  const [zoneSeverity, setZoneSeverity] = useState<AlertSeverity>("warning");
  const [zoneCoords, setZoneCoords] = useState({ x1: 0.7, y1: 0.15, x2: 0.96, y2: 0.85 });
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [tgEnabled, setTgEnabled] = useState(true);
  const [tgToken, setTgToken] = useState("");
  const [tgChatId, setTgChatId] = useState("");
  const [tgConfigured, setTgConfigured] = useState(false);

  useEffect(() => {
    if (!open) return;
    api
      .getTelegramStatus()
      .then((s) => {
        setTgEnabled(s.enabled);
        setTgConfigured(s.configured);
      })
      .catch(() => {});
  }, [open]);

  if (!open) return null;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    localStorage.setItem("elderguard_api_key", apiKey.trim());
    await onSaveThresholds(form);
    setStatusMsg("Configuration saved.");
  };

  const handleAddZone = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!zoneName.trim()) return;
    await onCreateZone({
      name: zoneName.trim(),
      ...zoneCoords,
      severity: zoneSeverity,
      enabled: true,
    });
    setZoneName("");
    setStatusMsg("Restricted zone added.");
  };

  const handleTelegramSave = async () => {
    try {
      const res = await api.saveTelegramConfig(tgEnabled, tgToken, tgChatId);
      setStatusMsg(res.message);
      const s = await api.getTelegramStatus();
      setTgConfigured(s.configured);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Failed to save Telegram settings");
    }
  };

  const handleTelegram = async () => {
    try {
      const msg = await onTestTelegram();
      setStatusMsg(msg);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Telegram test failed");
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-2xl border border-slate-700 bg-[#111827] shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <Settings className="h-5 w-5 text-cyan-400" />
            <h2 className="text-base font-semibold text-slate-100">
              Safety Thresholds, Zones & Privacy
            </h2>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="p-6 space-y-6">
          {statusMsg && (
            <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/10 px-4 py-2.5 text-xs text-cyan-200">
              {statusMsg}
            </div>
          )}

          {/* Thresholds Form */}
          <form onSubmit={handleSave} className="space-y-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Temporal Detection Thresholds
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <label className="block text-xs text-slate-300">
                Fall Torso Angle (deg)
                <input
                  type="number"
                  step="1"
                  value={form.fall_torso_angle_deg}
                  onChange={(e) => setForm({ ...form, fall_torso_angle_deg: Number(e.target.value) })}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-sm text-slate-100"
                />
              </label>
              <label className="block text-xs text-slate-300">
                Post-Fall Immobility (sec)
                <input
                  type="number"
                  step="0.5"
                  value={form.fall_immobility_sec}
                  onChange={(e) => setForm({ ...form, fall_immobility_sec: Number(e.target.value) })}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-sm text-slate-100"
                />
              </label>
              <label className="block text-xs text-slate-300">
                Inactivity Timer (sec)
                <input
                  type="number"
                  step="5"
                  value={form.inactivity_threshold_sec}
                  onChange={(e) =>
                    setForm({ ...form, inactivity_threshold_sec: Number(e.target.value) })
                  }
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-sm text-slate-100"
                />
              </label>
              <label className="block text-xs text-slate-300">
                Alert Cooldown (sec)
                <input
                  type="number"
                  step="1"
                  value={form.alert_cooldown_sec}
                  onChange={(e) => setForm({ ...form, alert_cooldown_sec: Number(e.target.value) })}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-sm text-slate-100"
                />
              </label>
            </div>

            {/* Privacy & Security */}
            <div className="rounded-xl border border-slate-800 bg-[#0B1120] p-4 space-y-3">
              <label className="flex items-center justify-between cursor-pointer">
                <div>
                  <div className="text-xs font-semibold text-slate-200">
                    Caregiver Snapshot Consent
                  </div>
                  <div className="text-[11px] text-slate-400">
                    Disabled by default. Only saves alert frames locally when explicitly enabled.
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={form.allow_snapshot_capture}
                  onChange={(e) => setForm({ ...form, allow_snapshot_capture: e.target.checked })}
                  className="h-4 w-4 accent-cyan-400"
                />
              </label>

              <label className="block text-xs text-slate-300 pt-2 border-t border-slate-800">
                <span className="flex items-center gap-1.5">
                  <Lock className="h-3.5 w-3.5 text-slate-400" />
                  Optional API Key (X-API-Key)
                </span>
                <input
                  type="password"
                  placeholder="Leave blank if ELDERGUARD_API_KEY is unset"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-[#111827] px-3 py-1.5 text-xs text-slate-100"
                />
              </label>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-3">
              <button
                type="submit"
                className="rounded-xl bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 transition"
              >
                Save Thresholds
              </button>
            </div>
          </form>

          {/* Telegram Automatic Collapse Alerts */}
          <div className="border-t border-slate-800 pt-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <Bell className="h-3.5 w-3.5 text-cyan-400" />
                Telegram Collapse & Emergency Alerts
              </h3>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                  tgConfigured
                    ? "bg-emerald-500/15 text-emerald-300"
                    : "bg-slate-800 text-slate-400"
                }`}
              >
                {tgConfigured ? "Connected" : "Not Configured"}
              </span>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#0B1120] p-4 space-y-3">
              <label className="flex items-center justify-between text-xs text-slate-200 cursor-pointer">
                <span>Automatically send Telegram alert when person collapses</span>
                <input
                  type="checkbox"
                  checked={tgEnabled}
                  onChange={(e) => setTgEnabled(e.target.checked)}
                  className="h-4 w-4 accent-cyan-400"
                />
              </label>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label className="block text-xs text-slate-300">
                  Bot Token (from @BotFather)
                  <input
                    type="password"
                    placeholder="123456789:ABCdef..."
                    value={tgToken}
                    onChange={(e) => setTgToken(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-[#111827] px-3 py-1.5 text-xs text-slate-100"
                  />
                </label>
                <label className="block text-xs text-slate-300">
                  Chat ID (from @userinfobot)
                  <input
                    type="text"
                    placeholder="e.g. 987654321"
                    value={tgChatId}
                    onChange={(e) => setTgChatId(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-[#111827] px-3 py-1.5 text-xs text-slate-100"
                  />
                </label>
              </div>

              <div className="flex flex-wrap items-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={handleTelegramSave}
                  className="rounded-lg bg-cyan-500/20 border border-cyan-500/40 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/30"
                >
                  Save Telegram Config
                </button>
                <button
                  type="button"
                  onClick={handleTelegram}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
                >
                  <Bell className="h-3.5 w-3.5 text-cyan-400" /> Send Test Message
                </button>
              </div>
            </div>
          </div>

          {/* Restricted Zones */}
          <div className="border-t border-slate-800 pt-5 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Restricted Danger Zones
            </h3>
            <div className="space-y-2">
              {zones.map((z) => (
                <div
                  key={z.id}
                  className="flex items-center justify-between rounded-xl border border-slate-800 bg-[#0B1120] px-3.5 py-2.5 text-xs"
                >
                  <div>
                    <span className="font-semibold text-slate-200">{z.name}</span>
                    <span className="ml-2 font-mono text-[11px] text-slate-400">
                      [{z.x1.toFixed(2)}, {z.y1.toFixed(2)}] → [{z.x2.toFixed(2)}, {z.y2.toFixed(2)}]
                    </span>
                  </div>
                  <button
                    onClick={() => onDeleteZone(z.id)}
                    className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-rose-400"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>

            <form onSubmit={handleAddZone} className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2">
              <input
                type="text"
                placeholder="Zone name (e.g. Stove)"
                value={zoneName}
                onChange={(e) => setZoneName(e.target.value)}
                className="rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-100"
              />
              <select
                value={zoneSeverity}
                onChange={(e) => setZoneSeverity(e.target.value as AlertSeverity)}
                className="rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-100"
              >
                <option value="warning">Warning Severity</option>
                <option value="critical">Critical Severity</option>
              </select>
              <button
                type="submit"
                className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-800 px-3 py-2 text-xs font-medium text-slate-100 hover:bg-slate-700"
              >
                <Plus className="h-3.5 w-3.5" /> Add Zone
              </button>
              <div className="sm:col-span-3 grid grid-cols-4 gap-2 text-[11px] text-slate-400">
                <label>
                  x1
                  <input
                    type="number"
                    step="0.05"
                    min="0"
                    max="1"
                    value={zoneCoords.x1}
                    onChange={(e) => setZoneCoords({ ...zoneCoords, x1: Number(e.target.value) })}
                    className="mt-0.5 w-full rounded border border-slate-800 bg-[#0B1120] px-2 py-1 text-slate-200"
                  />
                </label>
                <label>
                  y1
                  <input
                    type="number"
                    step="0.05"
                    min="0"
                    max="1"
                    value={zoneCoords.y1}
                    onChange={(e) => setZoneCoords({ ...zoneCoords, y1: Number(e.target.value) })}
                    className="mt-0.5 w-full rounded border border-slate-800 bg-[#0B1120] px-2 py-1 text-slate-200"
                  />
                </label>
                <label>
                  x2
                  <input
                    type="number"
                    step="0.05"
                    min="0"
                    max="1"
                    value={zoneCoords.x2}
                    onChange={(e) => setZoneCoords({ ...zoneCoords, x2: Number(e.target.value) })}
                    className="mt-0.5 w-full rounded border border-slate-800 bg-[#0B1120] px-2 py-1 text-slate-200"
                  />
                </label>
                <label>
                  y2
                  <input
                    type="number"
                    step="0.05"
                    min="0"
                    max="1"
                    value={zoneCoords.y2}
                    onChange={(e) => setZoneCoords({ ...zoneCoords, y2: Number(e.target.value) })}
                    className="mt-0.5 w-full rounded border border-slate-800 bg-[#0B1120] px-2 py-1 text-slate-200"
                  />
                </label>
              </div>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
};
