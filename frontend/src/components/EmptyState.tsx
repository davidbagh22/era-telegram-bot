import type { ReactNode } from "react";

interface EmptyStateProps {
  text: string;
  title?: string;
  /** With an icon the state becomes a panel: use it when a whole screen or tab is empty. */
  icon?: ReactNode;
  actionLabel?: string;
  onAction?: () => void;
  children?: ReactNode;
}

/** Quiet empty / soft-error copy. Prefer this over ad-hoc muted paragraphs
 * so lists keep one voice and screen readers get a stable status region. */
export function EmptyState({ text, title, icon, actionLabel, onAction, children }: EmptyStateProps) {
  return (
    <div role="status" className={icon ? "era-empty era-empty--panel" : "era-empty"}>
      {icon ? <span className="era-empty__icon" aria-hidden="true">{icon}</span> : null}
      {title ? (
        <strong style={{ color: "var(--era-text)", fontSize: "0.95rem", fontWeight: 700 }}>
          {title}
        </strong>
      ) : null}
      <p style={{ margin: 0 }}>{text}</p>
      {children}
      {actionLabel && onAction ? (
        <button
          type="button"
          className={icon ? "era-btn-secondary" : "era-btn-ghost"}
          onClick={onAction}
          style={icon ? { marginTop: "0.6rem" } : { justifySelf: "start", paddingInline: "0.75rem" }}
        >
          {actionLabel}
        </button>
      ) : null}
    </div>
  );
}
