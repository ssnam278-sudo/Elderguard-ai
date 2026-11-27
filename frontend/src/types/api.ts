export type AlertSeverity = "info" | "warning" | "critical";

export type VerificationStatus =
  | "pending"
  | "confirmed"
  | "false_positive"
  | "resolved";

export type PostureLabel =
  | "standing"
  | "sitting"
  | "lying_rest"
  | "hunched"
  | "collapsed"
  | "unknown";

export type DemoScenario =
  | "normal_walk"
  | "calm_lying"
  | "sudden_fall"
  | "sos_gesture"
  | "zone_entry"
  | "prolonged_inactivity";

export interface RestrictedZone {
  id: string;
  name: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  severity: AlertSeverity;
  enabled: boolean;
}

export interface SafetyEvent {
  id: string;
  timestamp: string;
  event_type: string;
  severity: AlertSeverity;
  person_id: number | null;
  confidence: number;
  title: string;
  description: string;
  disclaimer: string;
  verification_status: VerificationStatus;
  verified_by: string | null;
  verified_at: string | null;
  snapshot_path: string | null;
  metadata: Record<string, string | number | boolean>;
}

export interface RuntimeThresholds {
  fall_torso_angle_deg: number;
  fall_drop_velocity_norm: number;
  fall_immobility_sec: number;
  inactivity_threshold_sec: number;
  sos_hold_frames: number;
  wandering_distance_norm: number;
  alert_cooldown_sec: number;
  allow_snapshot_capture: boolean;
  frame_width: number;
  frame_height: number;
  target_fps: number;
}

export interface PersonTelemetry {
  person_id: number;
  posture: PostureLabel;
  torso_angle_deg: number;
  motion_energy: number;
  inactivity_sec: number;
  fall_risk_score: number;
  sos_frames: number;
  in_restricted_zone: string | null;
  bbox_norm: [number, number, number, number];
}

export interface CameraHealth {
  status: "live" | "demo" | "reconnecting" | "error" | string;
  source: string;
  fps: number;
  resolution: string;
  model_loaded: boolean;
  model_name: string;
  last_frame_at: string | null;
  error_message: string | null;
}

export interface TelemetrySnapshot {
  timestamp: string;
  camera: CameraHealth;
  demo_mode: boolean;
  demo_scenario: DemoScenario;
  persons: PersonTelemetry[];
  active_alerts_count: number;
  latest_alert: SafetyEvent | null;
}

export type VideoJobStatus = "queued" | "processing" | "completed" | "failed";
export type RiskLevel = "low" | "medium" | "high" | "critical";

export interface VideoActivityEvent {
  id: string;
  job_id: string;
  timestamp_sec: number;
  end_timestamp_sec: number | null;
  activity: string;
  category: string;
  confidence: number;
  risk_level: RiskLevel;
  person_id: number | null;
  description: string;
}

export interface VideoFramePersonOverlay {
  person_id: number;
  bbox_norm: [number, number, number, number];
  posture: string;
  fall_risk_score: number;
  keypoints_norm: number[][];
}

export interface VideoFrameObservation {
  timestamp_sec: number;
  persons: VideoFramePersonOverlay[];
  objects: string[];
}

export interface VideoSummaryReport {
  overall_summary: string;
  activity_breakdown: Record<string, number>;
  important_events: string[];
  safety_concerns: string[];
  possible_fall_timestamps: number[];
  inactivity_periods: {
    person_id: number;
    start_sec: number;
    end_sec: number;
    duration_sec: number;
  }[];
  recommendations: string[];
  observed_facts: string[];
  uncertain_interpretations: string[];
}

export interface VideoJobInfo {
  id: string;
  filename: string;
  file_size_bytes: number;
  duration_sec: number;
  fps: number;
  width: number;
  height: number;
  total_frames: number;
  sampled_frames: number;
  processed_frames: number;
  progress_pct: number;
  status: VideoJobStatus;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
  events: VideoActivityEvent[];
  summary: VideoSummaryReport | null;
}

export interface TimestampCitation {
  timestamp_sec: number;
  label: string;
  activity: string;
  confidence: number;
}

export interface VideoAskResponse {
  question: string;
  answer: string;
  citations: TimestampCitation[];
  grounded: boolean;
}
