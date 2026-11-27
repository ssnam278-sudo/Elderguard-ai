import type {
  DemoScenario,
  RestrictedZone,
  RuntimeThresholds,
  SafetyEvent,
  TelemetrySnapshot,
  VerificationStatus,
  VideoAskResponse,
  VideoFrameObservation,
  VideoJobInfo,
} from "../types/api";

const BACKEND_ORIGIN = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "");
const API_BASE = BACKEND_ORIGIN ? `${BACKEND_ORIGIN}/api` : "/api";

function getHeaders(): HeadersInit {
  const apiKey = localStorage.getItem("elderguard_api_key") || "";
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (apiKey) {
    headers["X-API-Key"] = apiKey;
  }
  return headers;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...getHeaders(),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => request<TelemetrySnapshot>("/health"),
  listEvents: (limit = 100) => request<SafetyEvent[]>(`/events?limit=${limit}`),
  verifyEvent: (eventId: string, status: VerificationStatus, verifiedBy = "caregiver", note?: string) =>
    request<SafetyEvent>(`/events/${eventId}/verify`, {
      method: "POST",
      body: JSON.stringify({ status, verified_by: verifiedBy, note }),
    }),
  clearEvents: () => request<{ ok: boolean; message: string }>("/events", { method: "DELETE" }),
  listZones: () => request<RestrictedZone[]>("/zones"),
  createZone: (zone: Omit<RestrictedZone, "id">) =>
    request<RestrictedZone>("/zones", {
      method: "POST",
      body: JSON.stringify(zone),
    }),
  updateZone: (id: string, zone: Omit<RestrictedZone, "id">) =>
    request<RestrictedZone>(`/zones/${id}`, {
      method: "PUT",
      body: JSON.stringify(zone),
    }),
  deleteZone: (id: string) => request<{ ok: boolean; message: string }>(`/zones/${id}`, { method: "DELETE" }),
  getSettings: () => request<RuntimeThresholds>("/settings"),
  updateSettings: (settings: RuntimeThresholds) =>
    request<RuntimeThresholds>("/settings", {
      method: "PUT",
      body: JSON.stringify(settings),
    }),
  toggleCamera: (enabled: boolean) =>
    request<{ ok: boolean; message: string }>("/camera/toggle", {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),
  toggleDemo: (enabled: boolean, scenario?: DemoScenario) =>
    request<{ ok: boolean; message: string }>("/demo", {
      method: "POST",
      body: JSON.stringify({ enabled, scenario }),
    }),
  setDemoScenario: (scenario: DemoScenario) =>
    request<{ ok: boolean; message: string }>(`/demo/scenario/${scenario}`, {
      method: "POST",
    }),
  getTelegramStatus: () =>
    request<{
      enabled: boolean;
      configured: boolean;
      has_token: boolean;
      chat_id_masked: string;
    }>("/notifications/telegram/status"),
  saveTelegramConfig: (enabled: boolean, botToken: string, chatId: string) =>
    request<{ ok: boolean; message: string }>("/notifications/telegram/config", {
      method: "PUT",
      body: JSON.stringify({
        enabled,
        bot_token: botToken.trim() || null,
        chat_id: chatId.trim(),
      }),
    }),
  testTelegram: () =>
    request<{ ok: boolean; message: string }>("/notifications/telegram/test", {
      method: "POST",
    }),

  // Video Intelligence APIs
  uploadVideo: (file: File, onProgress?: (pct: number) => void): Promise<VideoJobInfo> =>
    new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE}/videos/upload`);
      const apiKey = localStorage.getItem("elderguard_api_key") || "";
      if (apiKey) xhr.setRequestHeader("X-API-Key", apiKey);

      xhr.upload.onprogress = (evt) => {
        if (evt.lengthComputable && onProgress) {
          onProgress(Math.round((evt.loaded / evt.total) * 100));
        }
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(JSON.parse(xhr.responseText) as VideoJobInfo);
        } else {
          try {
            const err = JSON.parse(xhr.responseText);
            reject(new Error(err.detail || `Upload failed (${xhr.status})`));
          } catch {
            reject(new Error(xhr.responseText || `Upload failed (${xhr.status})`));
          }
        }
      };
      xhr.onerror = () => reject(new Error("Network error during upload"));
      const form = new FormData();
      form.append("file", file);
      xhr.send(form);
    }),

  startVideoAnalysis: (jobId: string, sampleFps = 4.0) =>
    request<VideoJobInfo>(`/videos/${jobId}/analyze`, {
      method: "POST",
      body: JSON.stringify({ sample_fps: sampleFps }),
    }),

  listVideos: () => request<VideoJobInfo[]>("/videos"),
  getVideoJob: (jobId: string) => request<VideoJobInfo>(`/videos/${jobId}`),
  getVideoObservations: (jobId: string) =>
    request<VideoFrameObservation[]>(`/videos/${jobId}/observations`),
  askAboutVideo: (jobId: string, question: string) =>
    request<VideoAskResponse>(`/videos/${jobId}/ask`, {
      method: "POST",
      body: JSON.stringify({ question }),
    }),
  deleteVideoJob: (jobId: string) =>
    request<{ ok: boolean; message: string }>(`/videos/${jobId}`, { method: "DELETE" }),
  getVideoStreamUrl: (jobId: string) =>
    BACKEND_ORIGIN
      ? `${BACKEND_ORIGIN}/api/videos/${jobId}/stream`
      : window.location.port === "5173"
      ? `http://${window.location.hostname}:8000/api/videos/${jobId}/stream`
      : `/api/videos/${jobId}/stream`,
};

export function getLiveMjpegUrl(): string {
  if (BACKEND_ORIGIN) {
    return `${BACKEND_ORIGIN}/api/stream/mjpeg`;
  }
  return window.location.port === "5173"
    ? `http://${window.location.hostname}:8000/api/stream/mjpeg`
    : "/api/stream/mjpeg";
}

export function createTelemetrySocket(
  onMessage: (snapshot: TelemetrySnapshot) => void,
  onStatusChange?: (connected: boolean) => void
): WebSocket {
  let wsUrl: string;
  if (BACKEND_ORIGIN) {
    const wsOrigin = BACKEND_ORIGIN.replace(/^http/i, "ws");
    wsUrl = `${wsOrigin}/api/ws/telemetry`;
  } else {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    wsUrl = `${proto}//${window.location.host}/api/ws/telemetry`;
  }
  const ws = new WebSocket(wsUrl);
  ws.onopen = () => onStatusChange?.(true);
  ws.onclose = () => onStatusChange?.(false);
  ws.onerror = () => onStatusChange?.(false);
  ws.onmessage = (evt) => {
    try {
      const parsed = JSON.parse(evt.data) as TelemetrySnapshot;
      onMessage(parsed);
    } catch {
      // ignore malformed frames
    }
  };
  return ws;
}
