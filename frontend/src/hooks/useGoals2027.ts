import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";

// Never persist a leader's scores or tasks. A denial invalidates the whole view.
export function useGoals2027<T>(request: () => Promise<T>, privateView = false) {
  const [data, setData] = useState<T | null>(null);
  const [failed, setFailed] = useState(false);
  const [denied, setDenied] = useState(false);
  const [tick, setTick] = useState(0);
  const refresh = useCallback(() => setTick(x => x + 1), []);
  useEffect(() => {
    let active = true;
    let loading = false;
    let blocked = false;
    const update = async () => {
      if (document.hidden || blocked || loading) return;
      loading = true;
      try {
        const result = await request();
        if (active && !document.hidden) {
          setData(result);
          setDenied(false);
          setFailed(false);
        }
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiError && [401, 403, 404].includes(err.status)) {
          blocked = true;
          setDenied(true);
          setData(null);
        } else {
          if (privateView) setData(null);
          setFailed(true);
        }
      } finally {
        loading = false;
      }
    };
    const visibility = () => {
      if (document.hidden && privateView) setData(null);
      if (!document.hidden) refresh();
    };
    void update();
    const timer = window.setInterval(() => void update(), 25000);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      active = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [request, tick, privateView, refresh]);
  return { data, failed, denied, refresh };
}

export const number = (n: number) => n.toLocaleString("ru-RU").replace(/(\d)(?=(\d{3})+$)/g, "$1\u00a0");
export const localDate = (iso: string) => new Date(iso).toLocaleDateString("ru-RU", {
  day: "numeric", month: "short", timeZone: "Asia/Yerevan",
});
export const localTime = (iso: string) => new Date(iso).toLocaleTimeString("ru-RU", {
  hour: "2-digit", minute: "2-digit", timeZone: "Asia/Yerevan",
});
