import { useEffect, useRef } from "react";

const LINES = [
  { color: "#9fe870", width: 2.5, speed: 0.0021, waves: 1.6, size: 1 },
  { color: "rgba(159,232,112,.45)", width: 2, speed: -0.0016, waves: 2.3, size: 0.7 },
  { color: "rgba(226,246,213,.28)", width: 1.5, speed: 0.0011, waves: 3.1, size: 0.5 },
];

/** The voice curve. It follows the microphone while you talk and Vici's voice while it answers. */
export function Curve({ level, state }) {
  const canvas = useRef(null);
  const mode = useRef(state);
  mode.current = state;

  useEffect(() => {
    const el = canvas.current;
    const g = el.getContext("2d");
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let height = 0;
    let frame;
    const draw = (now) => {
      const ratio = window.devicePixelRatio || 1;
      const [w, h] = [el.clientWidth, el.clientHeight];
      if (el.width !== w * ratio || el.height !== h * ratio) { el.width = w * ratio; el.height = h * ratio; }
      g.setTransform(ratio, 0, 0, ratio, 0, 0);
      g.clearRect(0, 0, w, h);
      const rest = mode.current === "thinking" ? 0.16 + 0.08 * Math.sin(now / 260) : mode.current === "paused" ? 0.01 : 0.05;
      height += (Math.max(rest, level.current) - height) * 0.16;
      for (const line of LINES) {
        g.beginPath();
        for (let x = 0; x <= w; x += 3) {
          const p = x / w;
          const envelope = Math.sin(Math.PI * p) ** 2; // pinned flat at both ends
          const phase = still ? 0 : now * line.speed;
          const y = h / 2 + Math.sin(p * Math.PI * 2 * line.waves + phase) * envelope * height * line.size * h * 0.46;
          if (x) g.lineTo(x, y); else g.moveTo(x, y);
        }
        g.strokeStyle = line.color;
        g.lineWidth = line.width;
        g.stroke();
      }
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [level]);

  return <canvas ref={canvas} className="live-curve" aria-hidden="true" />;
}
