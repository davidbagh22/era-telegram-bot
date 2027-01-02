import { useEffect, useRef, useState } from "react";
import { formatNumber } from "../utils/number";

const DURATION_MS = 700;

/** Rolls to the value. Screen readers and reduced motion get the final number at once. */
export function CountUp({ value }: { value: number }) {
  const still = typeof window === "undefined" || Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
  const [shown, setShown] = useState(still ? value : 0);
  const from = useRef(shown);
  useEffect(() => {
    if (still || from.current === value) { setShown(value); return undefined; }
    const start = performance.now();
    const origin = from.current;
    let frame = requestAnimationFrame(function tick(now) {
      const t = Math.min(1, Math.max(0, (now - start) / DURATION_MS));
      from.current = Math.round(origin + (value - origin) * (1 - (1 - t) ** 3));
      setShown(from.current);
      if (t < 1) frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [value, still]);
  return <><span aria-hidden="true">{formatNumber(shown)}</span><span className="era-sr-only">{formatNumber(value)}</span></>;
}
