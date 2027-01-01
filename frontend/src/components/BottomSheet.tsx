import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent, ReactNode } from "react";
import { createPortal } from "react-dom";
import { projectMomentum, rubberband, springTo } from "../motion/spring";
import { lockTelegramVerticalSwipes } from "../telegram/webApp";

interface BottomSheetProps {
  open: boolean;
  onClose: () => void;
  title?: string;
  children: ReactNode;
}

interface Drag {
  pointerId: number;
  /** Pointer position minus sheet offset at grab time, so the sheet never jumps. */
  grab: number;
  samples: { y: number; t: number }[];
}

const reducedMotion = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

/** Slides up from the bottom — the mobile-idiomatic equivalent of Modal.tsx
 * for this touch-only app (see frontend/e2e/*.spec.ts's fixed mobile
 * viewport). Prefer this over Modal for anything the user reaches for
 * with a thumb: confirmations on a card's own action row, quick pickers,
 * short in-context forms. Reach for Modal instead only when the content
 * genuinely wants to be centered (e.g. a first-load informational
 * dialog). The header can be dragged: the sheet follows the finger, a flick
 * down closes it, and it always leaves the way it came.
 * See docs/UI_DESIGN_SYSTEM.md. */
export function BottomSheet({ open, onClose, title, children }: BottomSheetProps) {
  // Stays rendered after `open` turns false, until the exit has played.
  const [present, setPresent] = useState(open);
  if (open && !present) setPresent(true);
  // Parents often clear their data while closing; keep the last open content.
  const content = useRef({ title, children });
  if (open) content.current = { title, children };

  const openNow = useRef(open);
  openNow.current = open;

  const backdropRef = useRef<HTMLDivElement>(null);
  const sheetRef = useRef<HTMLDivElement>(null);
  const offset = useRef<number | null>(null);
  const releaseVelocity = useRef(0);
  const drag = useRef<Drag | null>(null);
  const stop = useRef<() => void>(() => {});

  const place = (y: number) => {
    offset.current = y;
    const sheet = sheetRef.current;
    if (!sheet) return;
    // No transform at rest: it would re-anchor fixed children.
    sheet.style.transform = y === 0 ? "" : `translate3d(0, ${y}px, 0)`;
    const progress = Math.min(1, Math.max(0, 1 - y / (sheet.offsetHeight || 1)));
    backdropRef.current?.style.setProperty("--era-sheet-progress", String(progress));
  };

  const settle = (target: number, velocity: number, onRest?: () => void) => {
    stop.current();
    if (reducedMotion()) {
      place(target);
      onRest?.();
      return;
    }
    stop.current = springTo(offset.current ?? target, target, velocity, place, onRest);
  };

  useLayoutEffect(() => {
    const sheet = sheetRef.current;
    if (!sheet) return;
    // A leaving sheet must not take another tap or key press (double submit).
    sheet.inert = !open;
    if (open) {
      if (offset.current === null) place(sheet.offsetHeight);
      settle(0, 0);
    } else {
      drag.current = null;
      settle(sheet.offsetHeight, releaseVelocity.current, () => {
        offset.current = null;
        setPresent(false);
      });
    }
    releaseVelocity.current = 0;
    return () => stop.current();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  // Otherwise Telegram reads the same downward swipe as "minimise the app".
  useEffect(() => (open ? lockTelegramVerticalSwipes() : undefined), [open]);

  if (!open && !present) {
    return null;
  }

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (drag.current || (event.pointerType === "mouse" && event.button !== 0)) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    stop.current();
    drag.current = {
      pointerId: event.pointerId,
      grab: event.clientY - (offset.current ?? 0),
      samples: [{ y: event.clientY, t: event.timeStamp }],
    };
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const current = drag.current;
    if (!current || current.pointerId !== event.pointerId) return;
    current.samples = [
      ...current.samples.filter((sample) => event.timeStamp - sample.t < 100),
      { y: event.clientY, t: event.timeStamp },
    ];
    const y = event.clientY - current.grab;
    place(y < 0 ? rubberband(y, sheetRef.current?.offsetHeight ?? 1) : y);
  };

  const onPointerEnd = (event: ReactPointerEvent<HTMLDivElement>) => {
    const current = drag.current;
    if (!current || current.pointerId !== event.pointerId) return;
    drag.current = null;
    const samples = current.samples.filter((sample) => event.timeStamp - sample.t < 100);
    const first = samples[0];
    const last = samples[samples.length - 1];
    const velocity = first && last.t > first.t ? ((last.y - first.y) / (last.t - first.t)) * 1000 : 0;
    const y = offset.current ?? 0;
    const height = sheetRef.current?.offsetHeight ?? 0;
    const dismiss = event.type !== "pointercancel" && y > 0 && y + projectMomentum(velocity) > height / 2;
    if (dismiss) {
      releaseVelocity.current = velocity;
      onClose();
      // The owner may refuse to close (e.g. a request is running): come back.
      requestAnimationFrame(() => {
        if (!openNow.current || drag.current) return;
        releaseVelocity.current = 0;
        settle(0, 0);
      });
      return;
    }
    settle(0, velocity);
  };

  const shown = content.current;

  // Rendered at <body> so no ancestor transform/filter can re-anchor `position: fixed`.
  return createPortal(
    <div
      ref={backdropRef}
      className="era-overlay-backdrop era-sheet-backdrop"
      onClick={open ? onClose : undefined}
      aria-hidden={open ? undefined : true}
      style={{ display: "flex", alignItems: "flex-end", justifyContent: "center", pointerEvents: open ? undefined : "none" }}
    >
      <div
        ref={sheetRef}
        className="era-bottom-sheet"
        role="dialog"
        aria-modal="true"
        aria-label={shown.title}
        onClick={(event) => event.stopPropagation()}
        style={{
          width: "100%",
          maxWidth: "28rem",
          borderTopLeftRadius: "var(--era-radius-sheet)",
          borderTopRightRadius: "var(--era-radius-sheet)",
          background: "var(--era-surface)",
          // The second shadow fills the gap while the sheet is pulled upwards.
          boxShadow: "var(--era-shadow-overlay), 0 8rem 0 var(--era-surface)",
          padding: "0 1.25rem calc(1.25rem + var(--era-safe-bottom))",
          zIndex: 41,
        }}
      >
        <div
          className="era-sheet-header"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerEnd}
          onPointerCancel={onPointerEnd}
        >
          <div className="era-sheet-grabber" aria-hidden="true" />
          {shown.title && (
            <h2 style={{ fontFamily: "var(--era-font-display)", fontSize: "var(--era-text-xl)", margin: 0 }}>
              {shown.title}
            </h2>
          )}
        </div>
        {shown.children}
      </div>
    </div>,
    document.body,
  );
}
