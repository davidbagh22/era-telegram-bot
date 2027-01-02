import { useEffect, useRef, useState } from "react";
import { createFlame } from "../motion/flame";
import { useMotionPreference } from "../motion/MotionPreference";
import { FLAME_STAGES } from "../utils/flameStage";

const FRAME_MS = 33;
const JOY_MS = 1100;

interface MascotProps {
  size?: number;
  /** Role step, 0–5 (flameStage.ts): sets the colour and how much of the frame the fire fills. */
  stage?: number;
  /** A new value makes the flame flare up and hop. 0 keeps it calm. */
  joy?: number;
  round?: boolean;
}

/** «Огонёк», the ERA mascot: a live flame with a face. It burns in WebGL;
 * without WebGL a drawn flame takes its place. Still when motion is off. */
export function Mascot({ size = 72, stage = 0, joy = 0, round = false }: MascotProps) {
  const { motionAllowed, liveBackground } = useMotionPreference();
  const moving = motionAllowed && liveBackground;
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const frameRef = useRef<HTMLSpanElement | null>(null);
  const joyAt = useRef(-JOY_MS);
  const [drawn, setDrawn] = useState(false);
  const step = Math.min(Math.max(stage, 0), FLAME_STAGES.length - 1);
  const { palette } = FLAME_STAGES[step];
  const ratio = Math.min(2, window.devicePixelRatio || 1);

  useEffect(() => {
    if (!joy || !moving) return;
    joyAt.current = performance.now();
    frameRef.current?.animate?.(
      [{ transform: "none" }, { transform: "scale(1.08, 0.9)", offset: 0.18 }, { transform: "translateY(-10px) scale(0.96, 1.07)", offset: 0.48 }, { transform: "scale(1.04, 0.95)", offset: 0.78 }, { transform: "none" }],
      { duration: 560, easing: "ease-out" },
    );
  }, [joy, moving]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || drawn) return;
    const flame = createFlame(canvas, palette, 0.88 + step * 0.024);
    if (!flame) { setDrawn(true); return; }
    const lost = (event: Event) => { event.preventDefault(); setDrawn(true); };
    canvas.addEventListener("webglcontextlost", lost);
    let request = 0;
    let last = 0;
    let visible = true;
    const draw = (now: number) => flame.draw(20 + (now % 600_000) / 1000, Math.max(0, 1 - (now - joyAt.current) / JOY_MS));
    const loop = (now: number) => {
      request = requestAnimationFrame(loop);
      if (now - last < FRAME_MS - 4) return;
      last = now;
      draw(now);
    };
    draw(0);
    let observer: IntersectionObserver | null = null;
    if (moving) {
      request = requestAnimationFrame(loop);
      observer = new IntersectionObserver(([entry]) => {
        if (entry.isIntersecting === visible) return;
        visible = entry.isIntersecting;
        cancelAnimationFrame(request);
        if (visible) request = requestAnimationFrame(loop);
      });
      observer.observe(canvas);
    }
    return () => {
      cancelAnimationFrame(request);
      observer?.disconnect();
      canvas.removeEventListener("webglcontextlost", lost);
      flame.dispose();
    };
  }, [drawn, moving, palette, step, size, ratio]);

  return (
    <span ref={frameRef} className="era-mascot" data-stage={step} aria-hidden="true" style={{ width: size, height: size, borderRadius: round ? "50%" : size * 0.3 }}>
      {drawn ? (
        <svg width={size} height={size} viewBox="0 0 64 64" fill="none">
          <path d="M33 5c2 8 15 15 17 28 1.7 14-7 25-18 25S12.5 46 14 33c.8-7 4.5-11 7-16 1 4 2.5 6 4.5 7C25 16 28 9 33 5Z" fill={palette[0]} />
          <path d="M33 19c1.5 6 11 11 11.5 19.500C45 47 39.5 54 32 54s-13-7-12.3-15c.4-5 3-8 5-11 .8 2.5 2 3.7 3.6 4.300C28 27 30 23 33 19Z" fill={palette[1]} />
          <ellipse cx="32" cy="43" rx="9.5" ry="8.5" fill={palette[2]} />
        </svg>
      ) : <canvas ref={canvasRef} width={Math.round(size * ratio)} height={Math.round(size * ratio)} />}
      <svg className="era-mascot__face" viewBox="0 0 64 64" fill="none" stroke="#1B1550" strokeLinecap="round">
        <g className="era-mascot__eyes">{joy > 0
          ? <path d="M24.5 43q2.3-3.4 4.6 0M34.9 43q2.3-3.4 4.6 0" strokeWidth="2.4" />
          : <path d="M27 41v2.400M37 41v2.4" strokeWidth="3.8" />}</g>
        <path d={joy > 0 ? "M28 47.500q4 5.5 8 0Z" : "M28.8 48q3.2 2.8 6.4 0"} strokeWidth="2" strokeLinejoin="round" fill={joy > 0 ? "#1B1550" : "none"} />
      </svg>
    </span>
  );
}
