import { useEffect, useRef, useState, type RefObject } from "react";
import { startDeviceTilt } from "../telegram/deviceTilt";
import { isLowEndAndroid } from "../telegram/webApp";
import { subscribeAccent } from "../theme/accentStore";
import { OrbitRenderer, type Ball, type Rgb01 } from "./renderer";

const FOCAL = 760; // px; how strongly depth changes size
const MAX_TILT = 0.34;
/** Resting depth and idle bob of each node, so the four never move as one plate. */
const DEPTH = [26, -18, 8, 34];
const PHASE = [0, 1.6, 3.1, 4.6];

const clamp = (v: number, limit: number) => Math.max(-limit, Math.min(limit, v));

function readRgb(root: HTMLElement, name: string, fallback: Rgb01): Rgb01 {
  const parts = getComputedStyle(root).getPropertyValue(name).split(",").map(Number);
  return parts.length === 3 && parts.every(Number.isFinite) ? [parts[0] / 255, parts[1] / 255, parts[2] / 255] : fallback;
}

/** White labels sit on the spheres: light accents (lime, yellow) are deepened until they read. */
function underWhiteText(c: Rgb01): Rgb01 {
  const lum = 0.2126 * c[0] ** 2.2 + 0.7152 * c[1] ** 2.2 + 0.0722 * c[2] ** 2.2;
  const k = Math.min(1, (0.2 / lum) ** (1 / 2.2));
  return [c[0] * k, c[1] * k, c[2] * k];
}

interface Spring { x: number; v: number }

/** Semi-implicit spring step, true while still moving; slightly under-damped, so a released orbit sways once. */
function step(s: Spring, target: number, dt: number): boolean {
  s.v += ((target - s.x) * 90 - s.v * 13) * dt;
  s.x += s.v * dt;
  return Math.abs(s.v) > 0.002 || Math.abs(target - s.x) > 0.002;
}

/**
 * Draws the real 3D orbit under the DOM labels. The buttons keep their fixed hit
 * areas; only their contents follow the projected spheres.
 * Returns true once the first frame is on screen.
 */
export function useOrbit3d(rootRef: RefObject<HTMLDivElement>, canvasRef: RefObject<HTMLCanvasElement>, running: boolean): boolean {
  const [ready, setReady] = useState(false);
  const [generation, setGeneration] = useState(0);
  const runningRef = useRef(running);
  runningRef.current = running;
  const wake = useRef<() => void>(() => {});

  useEffect(() => {
    const root = rootRef.current;
    const canvas = canvasRef.current;
    if (!root || !canvas || isLowEndAndroid()) return undefined;
    const renderer = OrbitRenderer.create(canvas);
    if (!renderer) return undefined;

    const nodes = [...root.querySelectorAll<HTMLElement>(".era-orbit-node")];
    const contents = nodes.map((node) => node.querySelector<HTMLElement>(".era-orbit-node__content")!);
    const core = root.querySelector<HTMLElement>(".era-orbit-navigator__center")!;

    let size = { width: 0, height: 0 };
    let places: { x: number; y: number; r: number }[] = [];
    let accent: Rgb01 = [0.89, 0.09, 0.24];
    let tints: Rgb01[] = [];
    const measure = () => {
      const box = canvas.getBoundingClientRect();
      size = { width: box.width, height: box.height };
      const rootBox = root.getBoundingClientRect();
      const ox = rootBox.left - box.left - box.width / 2;
      const oy = rootBox.top - box.top - box.height / 2;
      // offset* ignores transforms, so a running entrance does not skew the layout.
      places = [core, ...nodes].map((el, i) => i === 0
        ? { x: ox + rootBox.width / 2, y: -(oy + rootBox.height / 2), r: el.offsetWidth * 0.56 }
        : {
          x: ox + el.offsetLeft + el.offsetWidth / 2,
          y: -(oy + el.offsetTop + el.offsetHeight / 2),
          r: Math.min(el.offsetWidth, el.offsetHeight) * 0.485,
        });
    };
    const readColours = () => {
      accent = readRgb(document.documentElement, "--era-accent-rgb", accent);
      tints = [accent, ...nodes.map((node) => readRgb(node, "--flow-node-rgb", [0.35, 0.32, 0.9]))].map(underWhiteText);
    };

    // Reduced motion: one fixed pose, no response to the finger beyond the normal tap.
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const tiltX: Spring = { x: 0.04, v: 0 };
    const tiltY: Spring = { x: -0.06, v: 0 };
    const press: Spring[] = Array.from({ length: 5 }, () => ({ x: 0, v: 0 }));
    const pressed = [0, 0, 0, 0, 0];
    const device = { x: 0, y: 0 };
    let drag: { id: number; x: number; y: number; dx: number; dy: number } | null = null;
    let time = 0;
    let last = 0;
    let frame = 0;
    let visible = true;
    let lost = false;

    const draw = (now: number) => {
      frame = 0;
      const ms = last ? now - last : 16;
      // 120 Hz screens: every second frame is enough and halves the battery cost.
      if (ms < 11) { request(); return; }
      last = now;
      const dt = Math.min(ms, 40) / 1000;
      const live = runningRef.current;
      if (live) {
        time += dt;
        if (!renderer.keepsUp(ms)) { fallBack(); return; }
      }
      const idleX = live ? Math.sin(time * 0.5) * 0.05 : 0.04;
      const idleY = live ? Math.sin(time * 0.37 + 1) * 0.08 : -0.06;
      let moving = step(tiltX, clamp(idleX + device.x + (drag ? drag.dy / 260 : 0), MAX_TILT), dt);
      moving = step(tiltY, clamp(idleY + device.y + (drag ? drag.dx / 220 : 0), MAX_TILT), dt) || moving;
      press.forEach((s, i) => { moving = step(s, pressed[i], dt) || moving; });

      const cx = Math.cos(tiltX.x), sx = Math.sin(tiltX.x), cy = Math.cos(tiltY.x), sy = Math.sin(tiltY.x);
      const balls: Ball[] = places.map((place, i) => {
        const bob = i && live ? Math.sin(time * 1.25 + PHASE[i - 1]) * 4 : 0;
        const z0 = (i ? DEPTH[i - 1] : 0) - press[i].x * 46;
        const y0 = place.y + bob;
        const y1 = y0 * cx - z0 * sx;
        const z1 = y0 * sx + z0 * cx;
        const x2 = place.x * cy + z1 * sy;
        const z2 = -place.x * sy + z1 * cy;
        const scale = FOCAL / (FOCAL - z2);
        return { x: x2 * scale, y: y1 * scale, z: z2, r: place.r * scale, tint: tints[i], press: press[i].x };
      });
      renderer.draw({ ...size, time, tilt: [tiltX.x, tiltY.x], accent, balls });
      contents.forEach((el, i) => {
        const ball = balls[i + 1];
        const home = places[i + 1];
        el.style.transform = `translate3d(${(ball.x - home.x).toFixed(2)}px, ${(home.y - ball.y).toFixed(2)}px, 0) scale(${(ball.r / home.r).toFixed(4)})`;
      });
      if (live || drag || moving) request();
      else last = 0;
    };
    const request = () => {
      if (!frame && visible && !lost && document.visibilityState !== "hidden") frame = requestAnimationFrame(draw);
    };
    // The sensor costs battery: only while the orbit is on screen and playing.
    let offDevice: (() => void) | null = null;
    const syncDevice = () => {
      const wanted = runningRef.current && visible && !lost && document.visibilityState !== "hidden";
      if (wanted && !offDevice) offDevice = startDeviceTilt((x, y) => { device.x = x; device.y = y; });
      if (!wanted && offDevice) {
        offDevice();
        offDevice = null;
        device.x = 0;
        device.y = 0;
      }
    };
    wake.current = () => { last = 0; syncDevice(); request(); };

    const drop = () => { drag = null; pressed.fill(0); request(); };
    const onDown = (event: PointerEvent) => {
      if (drag || event.button !== 0 || reduced?.matches) return;
      drag = { id: event.pointerId, x: event.clientX, y: event.clientY, dx: 0, dy: 0 };
      const index = nodes.findIndex((node) => node.contains(event.target as Node));
      if (index >= 0) pressed[index + 1] = 1;
      request();
    };
    const onMove = (event: PointerEvent) => {
      if (!drag || drag.id !== event.pointerId) return;
      // The release was lost (context menu, window switch).
      if (event.pointerType === "mouse" && !event.buttons) { drop(); return; }
      drag.dx = event.clientX - drag.x;
      drag.dy = event.clientY - drag.y;
      if (Math.hypot(drag.dx, drag.dy) > 10) pressed.fill(0);
    };
    const onEnd = (event: PointerEvent) => {
      if (!drag || drag.id !== event.pointerId) return;
      const turned = event.type === "pointerup" && Math.hypot(drag.dx, drag.dy) > 10;
      drop();
      // Turning the orbit must not also open the section under the finger.
      if (turned) {
        const block = (click: Event) => { click.stopPropagation(); click.preventDefault(); };
        root.addEventListener("click", block, { capture: true, once: true });
        window.setTimeout(() => root.removeEventListener("click", block, { capture: true }), 60);
      }
    };
    const fallBack = () => {
      lost = true;
      cancelAnimationFrame(frame);
      contents.forEach((el) => { el.style.transform = ""; });
      syncDevice();
      setReady(false);
    };
    const onLost = (event: Event) => { event.preventDefault(); fallBack(); };
    // iOS drops the context in the background; rebuild when it hands it back.
    const onRestored = () => setGeneration((n) => n + 1);
    const onResize = new ResizeObserver(() => { measure(); request(); });
    const onScreen = new IntersectionObserver((entries) => { visible = entries[entries.length - 1].isIntersecting; wake.current(); });

    measure();
    readColours();
    onResize.observe(root);
    onScreen.observe(root);
    const offAccent = subscribeAccent(() => { readColours(); request(); });
    syncDevice();
    root.addEventListener("pointerdown", onDown);
    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerup", onEnd);
    window.addEventListener("pointercancel", onEnd);
    window.addEventListener("blur", drop);
    document.addEventListener("visibilitychange", wake.current);
    canvas.addEventListener("webglcontextlost", onLost);
    canvas.addEventListener("webglcontextrestored", onRestored);
    draw(performance.now());
    setReady(true);

    return () => {
      cancelAnimationFrame(frame);
      onResize.disconnect();
      onScreen.disconnect();
      offAccent();
      offDevice?.();
      root.removeEventListener("pointerdown", onDown);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onEnd);
      window.removeEventListener("pointercancel", onEnd);
      window.removeEventListener("blur", drop);
      document.removeEventListener("visibilitychange", wake.current);
      canvas.removeEventListener("webglcontextlost", onLost);
      canvas.removeEventListener("webglcontextrestored", onRestored);
      contents.forEach((el) => { el.style.transform = ""; });
      renderer.dispose();
    };
  }, [rootRef, canvasRef, generation]);

  useEffect(() => { wake.current(); }, [running]);
  return ready;
}
