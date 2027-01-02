/** One line of the grouped menu: a label, an optional value and a chevron. */
export function MenuRow({ title, value, onClick, first = false, danger = false, disabled = false }: { title: string; value?: string; onClick: () => void; first?: boolean; danger?: boolean; disabled?: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      style={{ color: danger ? "var(--era-error)" : undefined, width: "100%", minHeight: 52, padding: "0.7rem 1rem", display: "flex", alignItems: "center", gap: "0.75rem", textAlign: "left", border: 0, borderTop: first ? 0 : "1px solid var(--era-border)", borderRadius: 0, background: "transparent", boxShadow: "none" }}
    >
      <strong style={{ flex: 1, minWidth: 0, overflowWrap: "break-word" }}>{title}</strong>
      {value && <span style={{ maxWidth: "55%", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)", fontWeight: 500 }}>{value}</span>}
      <span aria-hidden="true" style={{ color: "var(--era-text-muted)" }}>→</span>
    </button>
  );
}
