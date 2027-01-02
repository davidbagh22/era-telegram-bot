import { useEffect, useRef, useState } from "react";
import { formatNumber } from "../utils/number";

const DURATION_MS = 700;

function lastSeen(key: string): number | null {
  try {
    const raw = localStorage.getItem(key);
    return raw === null || !Number.isFinite(Number(raw)) ? null : Number(raw);
  } catch {
    return null;
  }
}

/** Rolls up only when the number has grown since the last visit, so an ordinary visit stays still.
    Screen readers and reduced motion get the final number at once. */
export function CountUp({ value, seenKey }: { value: number; seenKey: string }) {
  const [shown, setShown] = useState(() => {
    const seen = lastSeen(seenKey);
    const still = Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
    return still || seen === null || seen >= value ? value : seen;
  });
  const from = useRef(shown);
  useEffect(() => {
    try { localStorage.setItem(seenKey, String(value)); } catch { /* the next visit simply stays still */ }
    if (from.current >= value) { from.current = value; setShown(value); return undefined; }
    const start = performance.now();
    const origin = from.current;
    let frame = requestAnimationFrame(function tick(now) {
      const t = Math.min(1, Math.max(0, (now - start) / DURATION_MS));
      from.current = Math.round(origin + (value - origin) * (1 - (1 - t) ** 3));
      setShown(from.current);
      if (t < 1) frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [value, seenKey]);
  return <><span aria-hidden="true">{formatNumber(shown)}</span><span className="era-sr-only">{formatNumber(value)}</span></>;
}
