/**
 * Web Audio API loud SOS emergency alarm synthesizer (no external audio assets required).
 * Awaits AudioContext.resume() before scheduling tones so browser autoplay blocks don't drop audio.
 */

let audioCtx: AudioContext | null = null;
let lastPlayedAt = 0;

function getContext(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const Ctx =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctx) return null;
  if (!audioCtx) {
    audioCtx = new Ctx();
  }
  return audioCtx;
}

export function unlockAudio(): void {
  const ctx = getContext();
  if (ctx && ctx.state === "suspended") {
    ctx.resume().catch(() => {});
  }
}

export async function playCollapseAlarm(muted = false, cooldownMs = 2600): Promise<void> {
  if (muted) return;
  const nowMs = Date.now();
  if (nowMs - lastPlayedAt < cooldownMs) return;

  const ctx = getContext();
  if (!ctx) return;

  lastPlayedAt = nowMs;
  if (ctx.state === "suspended") {
    try {
      await ctx.resume();
    } catch {
      return;
    }
  }

  const start = ctx.currentTime + 0.02;

  const compressor = ctx.createDynamicsCompressor();
  compressor.threshold.setValueAtTime(-12, start);
  compressor.knee.setValueAtTime(10, start);
  compressor.ratio.setValueAtTime(8, start);
  compressor.connect(ctx.destination);

  // Loud SOS Morse pattern: ... (short) --- (long) ... (short)
  const pulses = [
    { offset: 0.00, dur: 0.11, freq: 1100 },
    { offset: 0.16, dur: 0.11, freq: 1100 },
    { offset: 0.32, dur: 0.11, freq: 1100 },
    { offset: 0.52, dur: 0.28, freq: 1320 },
    { offset: 0.86, dur: 0.28, freq: 1320 },
    { offset: 1.20, dur: 0.28, freq: 1320 },
    { offset: 1.56, dur: 0.11, freq: 1100 },
    { offset: 1.72, dur: 0.11, freq: 1100 },
    { offset: 1.88, dur: 0.11, freq: 1100 },
  ];

  for (const p of pulses) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "square";
    osc.frequency.setValueAtTime(p.freq, start + p.offset);

    gain.gain.setValueAtTime(0.001, start + p.offset);
    gain.gain.exponentialRampToValueAtTime(0.9, start + p.offset + 0.015);
    gain.gain.setValueAtTime(0.9, start + p.offset + p.dur - 0.02);
    gain.gain.exponentialRampToValueAtTime(0.001, start + p.offset + p.dur);

    osc.connect(gain);
    gain.connect(compressor);
    osc.start(start + p.offset);
    osc.stop(start + p.offset + p.dur + 0.02);
  }
}
