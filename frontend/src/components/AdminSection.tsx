import type { ReactNode } from "react";

export function AdminSectionHeader({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children?: ReactNode;
}) {
  return (
    <header className="era-admin-section-header">
      <h1>{title}</h1>
      {description && <p>{description}</p>}
      {children && <div className="era-admin-section-actions">{children}</div>}
    </header>
  );
}

export function AdminGroup({
  title,
  label,
  children,
}: {
  title: string;
  label?: string;
  children: ReactNode;
}) {
  return (
    <section className="era-admin-group" aria-label={label ?? title}>
      <h2>{title}</h2>
      <div className="era-admin-group-list">{children}</div>
    </section>
  );
}

export function AdminBackButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button type="button" className="era-admin-back" onClick={onClick}>
      ← {label}
    </button>
  );
}

export function AdminSubHeader({ title, description }: { title: string; description?: string }) {
  return (
    <div className="era-admin-subheader">
      <h2>{title}</h2>
      {description && <p>{description}</p>}
    </div>
  );
}
