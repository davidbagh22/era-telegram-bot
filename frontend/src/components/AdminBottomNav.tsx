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

export function AdminBottomNav({ active, onChange }: AdminBottomNavProps) {
  return (
    <nav
      aria-label="Разделы управления ЭРА"
      data-era-hide-on-keyboard
      style={{
        position: "sticky",
        bottom: "calc(0.6rem + var(--era-safe-bottom))",
        display: "flex",
        minWidth: 0,
        gap: "0.125rem",
        margin: "0 0.5rem 0",
        padding: "0.35rem",
        background: "var(--era-surface)",
        border: "1px solid var(--era-border)",
        borderRadius: "var(--era-radius-pill)",
        boxShadow: "var(--era-shadow-lift)",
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
              position: "relative",
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: "0.125rem",
              minHeight: "44px",
              flex: "1 1 0",
              minWidth: 0,
              background: "none",
              border: "none",
              color: isActive ? "var(--era-on-primary)" : "var(--era-text-muted)",
              fontFamily: "var(--era-font-body)",
              fontSize: "0.625rem",
              fontWeight: isActive ? 700 : 500,
              padding: "0.45rem 0.1rem",
              borderRadius: "var(--era-radius-pill)",
              transition: "color var(--era-motion-fast)",
              zIndex: 0,
            }}
          >
            {isActive && (
              <span
                aria-hidden="true"
                style={{
                  position: "absolute",
                  inset: 0,
                  borderRadius: "var(--era-radius-pill)",
                  background: "var(--era-gradient-signal)",
                  boxShadow: "var(--era-glow-violet)",
                  zIndex: -1,
                }}
              />
            )}
            <Icon width={20} height={20} />
            <span
              style={{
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
    </nav>
  );
}
