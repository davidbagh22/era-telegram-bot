import type { CSSProperties } from "react";
import { EventObject } from "./EventObject";

interface TypographyFeedCardProps {
  title: string;
  dateLine: string;
  /** ISO date. When given, the card is an event: date first and a 3D object by theme. */
  date?: string | null;
  onClick?: () => void;
  style?: CSSProperties;
}

const LONG_TITLE = 48;

/**
 * Public feed card: expressive title + one date line; events also get a 3D
 * object. No poster/cover, badges, CTAs, or nested controls.
 */
export function TypographyFeedCard({ title, dateLine, date, onClick, style }: TypographyFeedCardProps) {
  const isEvent = Boolean(date);
  const heading = <h3 className="era-typography-feed-card__title" data-long={title.length > LONG_TITLE ? "true" : undefined}>{title}</h3>;
  const when = <p className="era-typography-feed-card__date">{dateLine}</p>;
  return (
    <button
      type="button"
      className={isEvent ? "era-typography-feed-card era-typography-feed-card--event era-card" : "era-typography-feed-card era-card"}
      onClick={onClick}
      aria-label={`${title}. ${dateLine}`}
      style={style}
    >
      {isEvent ? <>{when}{heading}<EventObject title={title} /></> : <>{heading}{when}</>}
    </button>
  );
}
