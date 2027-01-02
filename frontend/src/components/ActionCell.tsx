import type { ReactNode } from "react";

interface ActionCellProps {
  title: string;
  description?: string;
  meta?: ReactNode;
  leading?: ReactNode;
  onClick: () => void;
  active?: boolean;
  /** Small count pill, e.g. pending applications. Hidden when empty or 0. */
  badge?: number | string | null;
}

/**
 * ERA's primary section-entry pattern. A full-width cell replaces horizontal
 * pill/segmented navigation and keeps section choices readable on narrow
 * Telegram viewports.
 */
export function ActionCell({
  title,
  description,
  meta,
  leading,
  onClick,
  active = false,
  badge = null,
}: ActionCellProps) {
  return (
    <button
      type="button"
      className="era-card"
      onClick={onClick}
      aria-current={active ? "page" : undefined}
      style={{
        width: "100%",
        minWidth: 0,
        minHeight: "4.5rem",
        padding: "0.875rem 1rem",
        display: "flex",
        alignItems: "center",
        gap: "0.875rem",
        textAlign: "left",
        borderRadius: "var(--era-radius-card)",
        border: active ? "1px solid var(--era-border-strong)" : "1px solid var(--era-border)",
        background: active
          ? "linear-gradient(135deg, rgba(var(--era-accent-rgb), 0.16), rgba(var(--era-accent-text-rgb), 0.06)), var(--era-surface)"
          : "var(--era-surface)",
        boxShadow: "var(--era-shadow-soft)",
        color: "var(--era-text)",
      }}
    >
      {leading && (
        <span
          aria-hidden="true"
          style={{
            width: 42,
            height: 42,
            borderRadius: 14,
            flexShrink: 0,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            background: "#ffffff",
            color: "var(--era-primary)",
            boxShadow: "var(--era-shadow-white)",
          }}
        >
          {leading}
        </span>
      )}
      <span style={{ flex: 1, minWidth: 0 }}>
        <strong
          style={{
            display: "block",
            fontSize: "var(--era-text-lg)",
            lineHeight: 1.25,
            overflowWrap: "break-word",
            wordBreak: "normal",
            hyphens: "none",
          }}
        >
          {title}
        </strong>
        {description && (
          <span
            style={{
              display: "block",
              marginTop: "0.2rem",
              color: "var(--era-text-muted)",
              fontSize: "var(--era-text-sm)",
              fontWeight: 500,
              lineHeight: 1.35,
              overflowWrap: "break-word",
              wordBreak: "normal",
              hyphens: "none",
            }}
          >
            {description}
          </span>
        )}
        {meta && (
          <span
            style={{
              display: "block",
              marginTop: "0.35rem",
              color: "var(--era-text-muted)",
              fontSize: "var(--era-text-xs)",
              fontWeight: 600,
              overflowWrap: "break-word",
              wordBreak: "normal",
            }}
          >
            {meta}
          </span>
        )}
      </span>
      {badge !== null && badge !== undefined && badge !== 0 && badge !== "" && (
        <span
          style={{
            minWidth: "1.6rem",
            padding: "0.15rem 0.5rem",
            borderRadius: 999,
            flexShrink: 0,
            textAlign: "center",
            fontSize: "var(--era-text-sm)",
            fontWeight: 800,
            background: "var(--era-red)",
            color: "#fff",
          }}
        >
          {badge}
        </span>
      )}
      <span aria-hidden="true" style={{ color: "var(--era-text-muted)", fontSize: "1.125rem", flexShrink: 0 }}>
        →
      </span>
    </button>
  );
}
