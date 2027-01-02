import { getTelegramWebApp } from "./webApp";

const LIMIT = 0.22;
const clamp = (v: number) => Math.max(-LIMIT, Math.min(LIMIT, v));

/**
 * Phone tilt through Telegram's DeviceOrientation (Bot API 8.0+), relative to how
 * the phone is held: the neutral pose slowly follows the hand.
 * Silently does nothing on older clients and on desktop.
 */
export function startDeviceTilt(onTilt: (x: number, y: number) => void): () => void {
  const webApp = getTelegramWebApp();
  const sensor = webApp?.DeviceOrientation;
  if (!webApp || !sensor?.start || !webApp.isVersionAtLeast?.("8.0")) return () => {};
  if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return () => {};
  let rest: { beta: number; gamma: number } | null = null;
  const onChange = () => {
    const { beta, gamma } = sensor;
    if (typeof beta !== "number" || typeof gamma !== "number") return;
    rest ??= { beta, gamma };
    rest.beta += (beta - rest.beta) * 0.01;
    rest.gamma += (gamma - rest.gamma) * 0.01;
    onTilt(clamp((beta - rest.beta) * 0.6), clamp((gamma - rest.gamma) * 0.6));
  };
  try {
    webApp.onEvent("deviceOrientationChanged", onChange);
    sensor.start({ refresh_rate: 33, need_absolute: false });
  } catch {
    return () => {};
  }
  return () => {
    webApp.offEvent?.("deviceOrientationChanged", onChange);
    try { sensor.stop?.(); } catch { /* client closed the sensor first */ }
  };
}
