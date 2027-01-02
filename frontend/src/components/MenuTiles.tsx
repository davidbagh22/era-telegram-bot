import type { ReactNode } from "react";

export type TileIcon = "history" | "vector" | "portfolio" | "rating" | "surveys" | "invite" | "phone" | "settings";

/** The part with the `m` class is the one that moves (motion.css, «Кнопки на Я»). */
const ICONS: Record<TileIcon, ReactNode> = {
  history: <><path d="M3 12a9 9 0 1 0 2.64-6.36" /><path d="M3 4v5h5" /><path className="m" d="M12 7.500V12l3 2" /></>,
  vector: <><circle cx="12" cy="12" r="9" /><path className="m" d="m15.5 8.5-2 5-5 2 2-5Z" /></>,
  portfolio: <><path className="m" d="M8.5 8V6a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v2" /><rect x="3.5" y="8" width="17" height="11" rx="2" /><path d="M3.5 13h17" /></>,
  rating: <><path d="M3 20.500h18" /><path className="m" d="M6.5 20v-6" /><path className="m" d="M12 20V5" /><path className="m" d="M17.5 20v-9" /></>,
  surveys: <><rect x="4.5" y="3.5" width="15" height="17" rx="2" /><path className="m" pathLength={1} d="m8 10.5 2.5 2.500L16 8" /><path d="M8 16.500h8" /></>,
  invite: <><circle cx="9.5" cy="8" r="3.3" /><path d="M3 19.500c.9-3.5 3.4-5.5 6.5-5.500s5.6 2 6.5 5.5" /><path className="m" d="M19 7v6M16 10h6" /></>,
  phone: <><rect x="6.5" y="2.5" width="11" height="19" rx="2.5" /><path d="M9.5 17.500h5" /><path className="m" d="M12 6.500v6.500m-2.5-2.500L12 13l2.5-2.5" /></>,
  settings: <><path d="M4 7h16M4 12h16M4 17h16" /><circle className="m" cx="9" cy="7" r="2.2" /><circle className="m" cx="15" cy="12" r="2.2" /><circle className="m" cx="8" cy="17" r="2.2" /></>,
};

export interface MenuTile { icon: TileIcon; title: string; value?: string; onClick: () => void }

/** The «Я» menu as buttons. An odd last button takes the whole row. */
export function MenuTiles({ items }: { items: MenuTile[] }) {
  return (
    <div className="era-menu-tiles">
      {items.map((item) => (
        <button key={item.title} type="button" className="era-menu-tile" onClick={item.onClick}>
          <span className={`era-menu-tile__icon era-menu-tile__icon--${item.icon}`} aria-hidden="true">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">{ICONS[item.icon]}</svg>
          </span>
          <span style={{ minWidth: 0, maxWidth: "100%" }}>
            <strong>{item.title}</strong>
            {item.value && <small>{item.value}</small>}
          </span>
        </button>
      ))}
    </div>
  );
}
