interface ScreenTitleProps {
  title: string;
  description?: string;
}

/** Large title for a tab's root screen: no card, so content starts higher. */
export function ScreenTitle({ title, description }: ScreenTitleProps) {
  return (
    <header style={{ padding: "0.35rem 0.15rem 0" }}>
      <h1 style={{ margin: 0, fontFamily: "var(--era-font-display)", fontSize: "clamp(1.75rem, 8vw, 2.25rem)", fontWeight: 800 }}>
        {title}
      </h1>
      {description && (
        <p style={{ margin: "0.5rem 0 0", color: "var(--era-text-secondary)", fontSize: "0.95rem" }}>{description}</p>
      )}
    </header>
  );
}
