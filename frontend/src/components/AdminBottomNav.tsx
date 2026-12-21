import { useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { AnalyticsIcon, CommsIcon, EventIcon, PeopleIcon, WorkIcon } from "./icons";

export type AdminGroup = "analytics" | "events" | "broadcasts" | "people" | "team";

const GROUPS: { key: AdminGroup; label: string; Icon: typeof AnalyticsIcon }[] = [
  { key: "analytics", label: "Аналитика", Icon: AnalyticsIcon },
  { key: "events", label: "События", Icon: EventIcon },
  { key: "broadcasts", label: "Рассылки", Icon: CommsIcon },
  { key: "people", label: "Люди", Icon: PeopleIcon },
  // Tasks, posts, departments, rights, leaders and goals live in their own window (2026-12).
  { key: "team", label: "Команда", Icon: WorkIcon },
];

interface AdminBottomNavProps {
  active: AdminGroup;
  onChange: (group: AdminGroup) => void;
}

export const ADMIN_NAV_HEIGHT_VAR = "--era-admin-nav-height";

export function AdminBottomNav({ active, onChange }: AdminBottomNavProps) {
  const navRef = useRef<HTMLElement>(null);

  // Content clearance follows the real dock height (font scaling, safe area),
  // so the last row of every section can always scroll above the dock.
  useLayoutEffect(() => {
    const nav = navRef.current;
    if (!nav) return;
    const root = document.documentElement;
    const publish = () => {
      const rect = nav.getBoundingClientRect();
      if (rect.height <= 0) return;
      const offset = Math.max(0, window.innerHeight - rect.bottom);
      root.style.setProperty(ADMIN_NAV_HEIGHT_VAR, `${Math.ceil(rect.height)}px`);
      root.style.setProperty("--era-admin-nav-space", `${Math.ceil(rect.height + offset)}px`);
    };
    publish();
    const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(publish) : null;
    observer?.observe(nav);
    window.addEventListener("resize", publish);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", publish);
      root.style.removeProperty(ADMIN_NAV_HEIGHT_VAR);
      root.style.removeProperty("--era-admin-nav-space");
    };
  }, []);

  return createPortal(
    <nav
      ref={navRef}
      aria-label="Разделы управления ЭРА"
      className="era-bottom-nav"
      data-era-hide-on-keyboard
      style={{
        position: "fixed",
        left: "50%",
        bottom: "calc(0.55rem + var(--era-safe-bottom) + var(--era-tg-hidden-bottom, 0px))",
        transform: "translateX(-50%)",
        width: "calc(100% - 1.25rem)",
        maxWidth: "32rem",
        display: "grid",
        gridTemplateColumns: `repeat(${GROUPS.length}, minmax(0, 1fr))`,
        alignItems: "stretch",
        gap: "0.125rem",
        padding: "0.3rem",
        background: "var(--era-nav-glass, var(--era-surface))",
        border: "1px solid var(--era-nav-border, var(--era-border))",
        borderRadius: "var(--era-radius-pill)",
        boxShadow: "var(--era-shadow-dock)",
        backdropFilter: "blur(22px) saturate(130%)",
        WebkitBackdropFilter: "blur(22px) saturate(130%)",
        overflow: "hidden",
        boxSizing: "border-box",
        zIndex: 32,
      }}
    >
      {GROUPS.map(({ key, label, Icon }) => {
        const isActive = key === active;
        return (
          <button
            key={key}
            type="button"
            onClick={() => onChange(key)}
            aria-current={isActive ? "page" : undefined}
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              gap: "0.14rem",
              width: "100%",
              maxWidth: "100%",
              minWidth: 0,
              minHeight: "48px",
              padding: "0.35rem 0.04rem",
              borderRadius: "var(--era-radius-pill)",
              border: "none",
              background: isActive ? "var(--era-primary)" : "transparent",
              boxShadow: "none",
              color: isActive ? "var(--era-on-primary)" : "var(--era-nav-muted, var(--era-text-muted))",
              fontFamily: "var(--era-font-body)",
              // Five sections must fit a 320px phone without clipping «Аналитика».
              fontSize: "clamp(0.6rem, 2.9vw, 0.75rem)",
              fontWeight: isActive ? 700 : 500,
              letterSpacing: "-0.02em",
              lineHeight: 1.1,
              overflow: "hidden",
              boxSizing: "border-box",
              transition:
                "background var(--era-motion-fast), color var(--era-motion-fast), transform var(--era-motion-tap)",
            }}
          >
            <Icon width={19} height={19} style={{ flexShrink: 0 }} />
            <span
              style={{
                display: "block",
                maxWidth: "100%",
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
              }}
            >
              {label}
            </span>
          </button>
        );
      })}
    </nav>,
    document.body,
  );
}
