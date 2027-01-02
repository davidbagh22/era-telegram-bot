import history from "../assets/menu3d/history.webp";
import invite from "../assets/menu3d/invite.webp";
import phone from "../assets/menu3d/phone.webp";
import portfolio from "../assets/menu3d/portfolio.webp";
import rating from "../assets/menu3d/rating.webp";
import settings from "../assets/menu3d/settings.webp";
import surveys from "../assets/menu3d/surveys.webp";
import vector from "../assets/menu3d/vector.webp";

/** Film strips of the same metallic objects as in «Афиша»: 24 rendered frames
 * in a row, the last one repeats the first. motion.css plays them. */
const STRIPS = { history, vector, portfolio, rating, surveys, invite, phone, settings };

export type TileIcon = keyof typeof STRIPS;
export interface MenuTile { icon: TileIcon; title: string; value?: string; onClick: () => void }

/** The «Я» menu as buttons. An odd last button takes the whole row. */
export function MenuTiles({ items }: { items: MenuTile[] }) {
  return (
    <div className="era-menu-tiles">
      {items.map((item, index) => (
        <button key={item.title} type="button" className="era-menu-tile" onClick={item.onClick}>
          <span className="era-menu-tile__object" aria-hidden="true">
            <img src={STRIPS[item.icon]} alt="" decoding="async" draggable={false} style={{ animationDelay: `${-((index * 5) % 8) * 0.5}s` }} />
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
