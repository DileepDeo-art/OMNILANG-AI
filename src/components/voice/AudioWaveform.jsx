import { useEffect, useState } from "react";

const BAR_COUNT = 28;
const IDLE_BARS = Array.from({ length: BAR_COUNT }, (_, idx) =>
  Math.round(18 + Math.sin(idx * 0.55) * 10)
);

export default function AudioWaveform({
  stream = null,
  active = false,
  mode = "idle", // idle | recording | processing | playing
}) {
  const [bars, setBars] = useState(IDLE_BARS);

  useEffect(() => {
    if (!active || !stream) {
      return;
    }

    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) {
      return;
    }

    let rafId = null;
    let audioCtx = null;
    let source = null;

    try {
      audioCtx = new AudioCtx();
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 64;
      analyser.smoothingTimeConstant = 0.78;

      source = audioCtx.createMediaStreamSource(stream);
      source.connect(analyser);

      const dataArray = new Uint8Array(analyser.frequencyBinCount);

      const tick = () => {
        analyser.getByteFrequencyData(dataArray);
        const nextBars = Array.from({ length: BAR_COUNT }, (_, i) => {
          const bin = dataArray[i % dataArray.length] || 0;
          return Math.max(12, Math.min(100, Math.round((bin / 255) * 100)));
        });
        setBars(nextBars);
        rafId = requestAnimationFrame(tick);
      };

      rafId = requestAnimationFrame(tick);
    } catch {
      // Gracefully fall back to static bars if Web Audio API fails
    }

    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      try {
        source?.disconnect();
      } catch {
        // Ignore
      }
      if (audioCtx && audioCtx.state !== "closed") {
        audioCtx.close().catch(() => {});
      }
    };
  }, [active, stream]);

  const displayBars = active && stream ? bars : IDLE_BARS;

  return (
    <div
      className={`audio-waveform audio-waveform-${mode}`}
      aria-hidden="true"
    >
      {displayBars.map((height, index) => (
        <span
          key={index}
          className="audio-waveform-bar"
          style={{
            height: `${height}%`,
            animationDelay: `${(index % 7) * 0.09}s`,
          }}
        />
      ))}
    </div>
  );
}
