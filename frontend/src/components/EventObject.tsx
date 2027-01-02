import book from "../assets/event3d/book.webp";
import bulb from "../assets/event3d/bulb.webp";
import calendar from "../assets/event3d/calendar.webp";
import cup from "../assets/event3d/cup.webp";
import film from "../assets/event3d/film.webp";
import heart from "../assets/event3d/heart.webp";
import mic from "../assets/event3d/mic.webp";
import pin from "../assets/event3d/pin.webp";
import star from "../assets/event3d/star.webp";
import team from "../assets/event3d/team.webp";

/** First match wins, so narrow themes stand before broad ones such as «встреча».
 * No lookbehind: iOS before 16.4 fails to parse it and the whole app stays blank. */
const THEMES: [RegExp, string][] = [
  [/турнир|соревнован|чемпионат|спорт|футбол|волейбол|шахмат|квиз|викторин|игр[аыо]|конкурс/i, cup],
  [/кино|фильм|театр|спектакл|видео|фото|медиа/i, film],
  [/книг|литератур|чтени|диктант|язык|(?:^|[^а-яё])курс|лекци|истори|поэ[зт]/i, book],
  [/волонт|добр(?!о пожал)|благотвор|помощ|донор|эколог|суббот/i, heart],
  [/поход|экскурси|поездк|путешеств|прогулк|лагер|маршрут/i, pin],
  [/лаборатор|(?:^|[^а-яё])иде[йяи]|мастер-?класс|воркшоп|тренинг|хакатон|проект/i, bulb],
  [/концерт|праздник|юбилей|день рождения|новый год|новогод|бал(?![а-яё])|фестивал|наград|преми[яи]/i, star],
  [/команд|знакомств|собрани|нетворк|актив/i, team],
  [/встреч|форум|конференц|дискусси|дебат|разговор|интервью|спикер|круглый стол/i, mic],
];

export function eventObjectSrc(title: string): string {
  return THEMES.find(([pattern]) => pattern.test(title))?.[1] ?? calendar;
}

/** Decorative metallic object picked by the event title. */
export function EventObject({ title }: { title: string }) {
  return (
    <span className="era-event-object" aria-hidden="true">
      <img src={eventObjectSrc(title)} alt="" width={330} height={330} decoding="async" draggable={false} />
    </span>
  );
}
