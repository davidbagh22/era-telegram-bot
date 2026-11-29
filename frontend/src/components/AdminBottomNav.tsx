import { useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { CommsIcon, EventIcon, HomeIcon, OverviewIcon, TaskIcon } from "./icons";

export type AdminGroup = "home" | "broadcasts" | "events" | "tasks" | "analytics";

const GROUPS: { key: AdminGroup; label: string; Icon: typeof HomeIcon }[] = [
  { key: "home", label: "Главная", Icon: HomeIcon },
  { key: "broadcasts", label: "Рассылки", Icon: CommsIcon },
  { key: "events", label: "События", Icon: EventIcon },
  { key: "tasks", label: "Задачи", Icon: TaskIcon },
  { key: "analytics", label: "Аналитика", Icon: OverviewIcon },
];

interface AdminBottomNavProps {
  active: AdminGroup;
  onChange: (group: AdminGroup) => void;
}

export const ADMIN_NAV_HEIGHT_VAR = "--era-admin-nav-height";

export function AdminBottomNav({ active, onChange }: AdminBottomNavProps) {
  const navRef = useRef<HTMLElement>(null);

  useLayoutEffect(() => {
    const nav = navRef.current;
    const root = document.documentElement;
    if (!nav) return undefined;
    const publish = () => root.style.setProperty(ADMIN_NAV_HEIGHT_VAR, `${Math.ceil(nav.getBoundingClientRect().height)}px`);
    publish();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(publish);
    observer?.observe(nav);
    return () => {
      observer?.disconnect();
      root.style.removeProperty(ADMIN_NAV_HEIGHT_VAR);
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
        bottom: "calc(0.55rem + var(--era-safe-bottom))",
        transform: "translateX(-50%)",
        width: "calc(100% - 1.25rem)",
        maxWidth: "32rem",
        display: "grid",
        gridTemplateColumns: "repeat(5, minmax(0, 1fr))",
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
              padding: "0.35rem 0.12rem",
              borderRadius: "var(--era-radius-pill)",
              border: "none",
              background: isActive ? "var(--era-primary)" : "transparent",
              boxShadow: "none",
              color: isActive ? "var(--era-on-primary)" : "var(--era-nav-muted, var(--era-text-muted))",
              fontFamily: "var(--era-font-body)",
              fontSize: "clamp(0.58rem, 2.55vw, 0.6875rem)",
              fontWeight: isActive ? 700 : 500,
              letterSpacing: "-0.01em",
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
