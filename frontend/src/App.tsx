import React, { useEffect, useState } from "react";
import {
  Activity,
  Clock,
  Film,
  LayoutDashboard,
  Settings,
  Shield,
  ShieldCheck,
  Video,
  Volume2,
  VolumeX,
} from "lucide-react";
import { api, createTelemetrySocket } from "./services/api";
import { playCollapseAlarm, unlockAudio } from "./utils/alertSound";
import type {
  DemoScenario,
  RestrictedZone,
  RuntimeThresholds,
  SafetyEvent,
  TelemetrySnapshot,
  VerificationStatus,
} from "./types/api";
import { LiveMonitor } from "./components/LiveMonitor";
import { TelemetryCharts, type TelemetryPoint } from "./components/TelemetryCharts";
import { EventTimeline } from "./components/EventTimeline";
import { SettingsModal } from "./components/SettingsModal";
import { EmergencyAlertModal } from "./components/EmergencyAlertModal";
import { VideoIntelligence } from "./components/VideoIntelligence";

type NavTab = "dashboard" | "live" | "video" | "events";

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<NavTab>("dashboard");
  const [telemetry, setTelemetry] = useState<TelemetrySnapshot | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [events, setEvents] = useState<SafetyEvent[]>([]);
  const [zones, setZones] = useState<RestrictedZone[]>([]);
  const [thresholds, setThresholds] = useState<RuntimeThresholds | null>(null);
  const [history, setHistory] = useState<TelemetryPoint[]>([]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [activeEmergency, setActiveEmergency] = useState<SafetyEvent | null>(null);
  const [soundMuted, setSoundMuted] = useState(false);

  // Unlock browser AudioContext on first user interaction
  useEffect(() => {
    const onInteract = () => unlockAudio();
    window.addEventListener("pointerdown", onInteract, { once: true });
    window.addEventListener("keydown", onInteract, { once: true });
    return () => {
      window.removeEventListener("pointerdown", onInteract);
      window.removeEventListener("keydown", onInteract);
    };
  }, []);

  const refreshEvents = async () => {
    try {
      const list = await api.listEvents(100);
      setEvents(list);
    } catch {
      // ignore transient startup errors
    }
  };

  useEffect(() => {
    refreshEvents();
    api.listZones().then(setZones).catch(() => {});
    api.getSettings().then(setThresholds).catch(() => {});

    const ws = createTelemetrySocket(
      (snap) => {
        setTelemetry(snap);
        const lead = snap.persons[0];
        if (lead) {
          setHistory((prev) => [
            ...prev.slice(-49),
            { risk: lead.fall_risk_score, motion: lead.motion_energy },
          ]);
        }
        const hasEmergencyPose = snap.persons.some(
          (p) => p.posture === "collapsed" || p.fall_risk_score >= 0.85 || p.sos_frames >= 3
        );
        if (hasEmergencyPose) {
          playCollapseAlarm(soundMuted);
        }
        if (snap.latest_alert) {
          setEvents((prev) => {
            if (prev.some((e) => e.id === snap.latest_alert!.id)) return prev;
            return [snap.latest_alert!, ...prev].slice(0, 100);
          });
          if (snap.latest_alert.severity === "critical") {
            setActiveEmergency(snap.latest_alert);
            playCollapseAlarm(soundMuted, 1000);
          }
        }
      },
      (connected) => setWsConnected(connected)
    );

      return () => ws.close();
  }, [soundMuted]);

  const handleToggleCamera = async (enabled: boolean) => {
    await api.toggleCamera(enabled);
  };

  const handleToggleDemo = async (enabled: boolean) => {
    await api.toggleDemo(enabled);
  };

  const handleSelectScenario = async (scenario: DemoScenario) => {
    await api.setDemoScenario(scenario);
  };

  const handleVerifyEvent = async (eventId: string, status: VerificationStatus) => {
    const updated = await api.verifyEvent(eventId, status);
    setEvents((prev) => prev.map((e) => (e.id === eventId ? updated : e)));
    if (activeEmergency?.id === eventId) {
      setActiveEmergency(null);
    }
  };

  const handleClearEvents = async () => {
    await api.clearEvents();
    setEvents([]);
  };

  const navItems: { id: NavTab; label: string; icon: React.ReactNode }[] = [
    { id: "dashboard", label: "Dashboard", icon: <LayoutDashboard className="h-4 w-4" /> },
    { id: "live", label: "Live Monitoring", icon: <Video className="h-4 w-4" /> },
    { id: "video", label: "Video Intelligence", icon: <Film className="h-4 w-4" /> },
    { id: "events", label: "Event History", icon: <Clock className="h-4 w-4" /> },
  ];

  return (
    <div className="min-h-screen bg-[#070B14] text-slate-100 flex">
      {/* Left Sidebar */}
      <aside className="hidden md:flex w-60 shrink-0 flex-col border-r border-slate-800/80 bg-[#0B1120]">
        <div className="flex items-center gap-3 px-5 py-4 border-b border-slate-800/80">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-500/25 to-emerald-500/20 border border-cyan-500/30 text-cyan-300">
            <Shield className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">ELDERGUARD AI</div>
            <div className="text-[10px] text-cyan-300 font-medium">YOLO11 + ByteTrack</div>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-1">
          {navItems.map((item) => (
            <button
              key={item.id}
              onClick={() => setActiveTab(item.id)}
              className={`w-full flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-xs font-medium transition ${
                activeTab === item.id
                  ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/30"
                  : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-200"
              }`}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}

          <button
            onClick={() => setSettingsOpen(true)}
            className="w-full flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-xs font-medium text-slate-400 hover:bg-slate-800/60 hover:text-slate-200 transition"
          >
            <Settings className="h-4 w-4" />
            <span>Settings</span>
          </button>
        </nav>

        <div className="p-4 border-t border-slate-800/80 text-[11px] text-slate-400 space-y-1.5">
          <div className="flex items-center gap-1.5 text-emerald-400 font-medium">
            <ShieldCheck className="h-3.5 w-3.5" />
            {telemetry?.camera.model_loaded ? "YOLO11 Pose Ready" : "Temporal Engine"}
          </div>
          <div className="text-[10px] text-slate-500">
            Privacy-first local processing
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Bar (Mobile Nav + Status) */}
        <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#0B1120]/90 backdrop-blur-md px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 md:hidden">
            <Shield className="h-5 w-5 text-cyan-400" />
            <span className="text-sm font-bold text-white">ELDERGUARD AI</span>
          </div>

          <div className="flex items-center gap-1.5 md:hidden overflow-x-auto">
            {navItems.map((item) => (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-medium ${
                  activeTab === item.id
                    ? "bg-cyan-500/20 text-cyan-200"
                    : "bg-slate-900 text-slate-400"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>

          <div className="hidden md:block">
            <h1 className="text-sm font-semibold text-slate-100">
              {navItems.find((n) => n.id === activeTab)?.label}
            </h1>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => {
                unlockAudio();
                setSoundMuted((m) => !m);
              }}
              title={soundMuted ? "Unmute collapse alarm" : "Mute collapse alarm"}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                soundMuted
                  ? "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
                  : "border-cyan-500/40 bg-cyan-500/15 text-cyan-200 hover:bg-cyan-500/25"
              }`}
            >
              {soundMuted ? (
                <>
                  <VolumeX className="h-3.5 w-3.5 text-rose-400" />
                  Alarm Muted
                </>
              ) : (
                <>
                  <Volume2 className="h-3.5 w-3.5 text-cyan-400" />
                  Alarm Sound ON
                </>
              )}
            </button>

            <button
              onClick={() => {
                setSoundMuted(false);
                void playCollapseAlarm(false, 0);
              }}
              className="rounded-xl border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-500/25 transition"
            >
              Test SOS Beep
            </button>

            <button
              onClick={() => setSettingsOpen(true)}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 transition"
            >
              <Settings className="h-3.5 w-3.5 text-cyan-400" />
              Settings & Zones
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-7xl w-full mx-auto space-y-6">
          {activeTab === "dashboard" && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
              <div className="lg:col-span-7 space-y-6">
                <LiveMonitor
                  telemetry={telemetry}
                  wsConnected={wsConnected}
                  onToggleCamera={handleToggleCamera}
                  onToggleDemo={handleToggleDemo}
                  onSelectScenario={handleSelectScenario}
                />
                <TelemetryCharts persons={telemetry?.persons || []} history={history} />
              </div>
              <div className="lg:col-span-5">
                <EventTimeline
                  events={events}
                  onVerify={handleVerifyEvent}
                  onClear={handleClearEvents}
                />
              </div>
            </div>
          )}

          {activeTab === "live" && (
            <div className="space-y-6">
              <LiveMonitor
                telemetry={telemetry}
                wsConnected={wsConnected}
                onToggleCamera={handleToggleCamera}
                onToggleDemo={handleToggleDemo}
                onSelectScenario={handleSelectScenario}
              />
              <TelemetryCharts persons={telemetry?.persons || []} history={history} />
            </div>
          )}

          {activeTab === "video" && <VideoIntelligence />}

          {activeTab === "events" && (
            <EventTimeline
              events={events}
              onVerify={handleVerifyEvent}
              onClear={handleClearEvents}
            />
          )}
        </main>

        <footer className="border-t border-slate-800/70 bg-[#0B1120] py-3 px-4 text-center text-[11px] text-slate-400">
          <span className="inline-flex items-center gap-1.5">
            <Activity className="h-3.5 w-3.5 text-cyan-400" />
            Safety Notice: ELDERGUARD AI flags possible emergencies for manual caregiver verification.
            It does not provide medical certainty and never substitutes for emergency services or human supervision.
          </span>
        </footer>
      </div>

      {thresholds && (
        <SettingsModal
          open={settingsOpen}
          thresholds={thresholds}
          zones={zones}
          onClose={() => setSettingsOpen(false)}
          onSaveThresholds={async (t) => {
            const saved = await api.updateSettings(t);
            setThresholds(saved);
          }}
          onCreateZone={async (z) => {
            const created = await api.createZone(z);
            setZones((prev) => [...prev, created]);
          }}
          onDeleteZone={async (id) => {
            await api.deleteZone(id);
            setZones((prev) => prev.filter((z) => z.id !== id));
          }}
          onTestTelegram={async () => {
            const res = await api.testTelegram();
            return res.message;
          }}
        />
      )}

      <EmergencyAlertModal
        alert={activeEmergency}
        onVerify={handleVerifyEvent}
        onDismiss={() => setActiveEmergency(null)}
      />
    </div>
  );
};

export default App;
