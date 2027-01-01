/** Critically damped spring (no overshoot), starting from the live value and velocity. */
export function springTo(
  from: number,
  target: number,
  velocity: number,
  onFrame: (value: number) => void,
  onRest?: () => void,
  response = 0.28,
): () => void {
  const omega = (2 * Math.PI) / response;
  const a = from - target;
  const b = velocity + omega * a;
  let start: number | null = null;
  let frame = requestAnimationFrame(function step(now) {
    start ??= now;
    const t = (now - start) / 1000;
    const decay = Math.exp(-omega * t);
    const offset = (a + b * t) * decay;
    const speed = (b - omega * (a + b * t)) * decay;
    if (Math.abs(offset) < 0.4 && Math.abs(speed) < 20) {
      onFrame(target);
      onRest?.();
      return;
    }
    onFrame(target + offset);
    frame = requestAnimationFrame(step);
  });
  return () => cancelAnimationFrame(frame);
}

/** Where a flick would come to rest, px from the release point (velocity in px/s). */
export function projectMomentum(velocity: number, deceleration = 0.998): number {
  return ((velocity / 1000) * deceleration) / (1 - deceleration);
}

/** Progressive resistance past a boundary. */
export function rubberband(overshoot: number, dimension: number, constant = 0.55): number {
  return (overshoot * dimension * constant) / (dimension + constant * Math.abs(overshoot));
}
