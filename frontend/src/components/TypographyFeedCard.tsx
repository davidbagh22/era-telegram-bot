import type { CSSProperties } from "react";

interface TypographyFeedCardProps {
  title: string;
  dateLine: string;
  /** ISO date (YYYY-MM-DD). When given, a white tear-off calendar tile shows the day. */
  date?: string | null;
  onClick?: () => void;
  style?: CSSProperties;
}

const LONG_TITLE = 48;

const MONTHS = ["ЯНВ", "ФЕВ", "МАР", "АПР", "МАЙ", "ИЮН", "ИЮЛ", "АВГ", "СЕН", "ОКТ", "НОЯ", "ДЕК"];

function calendarParts(date?: string | null): { day: string; month: string } | null {
  const match = date ? /^(\d{4})-(\d{2})-(\d{2})/.exec(date) : null;
  if (!match) return null;
  const month = MONTHS[Number(match[2]) - 1];
  return month ? { day: String(Number(match[3])), month } : null;
}

/**
 * Public feed card: expressive title + one date line, with an optional
 * calendar tile. No poster/cover, badges, CTAs, or nested controls.
 */
export function TypographyFeedCard({ title, dateLine, date, onClick, style }: TypographyFeedCardProps) {
  const cal = calendarParts(date);
  return (
    <button
      type="button"
      className={cal ? "era-typography-feed-card era-typography-feed-card--cal era-card" : "era-typography-feed-card era-card"}
      onClick={onClick}
      aria-label={`${title}. ${dateLine}`}
      style={style}
    >
      {cal && (
        <span className="era-cal-tile" aria-hidden="true">
          <span className="era-cal-tile__day">{cal.day}</span>
          <span className="era-cal-tile__month">{cal.month}</span>
        </span>
      )}
      <span className="era-typography-feed-card__body">
        <h3 className="era-typography-feed-card__title" data-long={title.length > LONG_TITLE ? "true" : undefined}>{title}</h3>
        <p className="era-typography-feed-card__date">{dateLine}</p>
      </span>
    </button>
  );
}
