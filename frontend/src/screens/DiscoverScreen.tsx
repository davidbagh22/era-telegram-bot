import { Card } from "../components/Card";
import { MonoLabel } from "../components/MonoLabel";
import { EmptyState } from "../components/EmptyState";
import { useAsync } from "../hooks/useAsync";
import { fetchGamesCatalog } from "../api/client";
import type { MiniAppUserSummary } from "../types/auth";
import { EditorBlocks } from "../components/EditorBlocks";

export type DiscoverCategory = "offers" | "leisure" | "points";
const go = (path: string) => { window.location.hash = "#/" + path; };
export function DiscoverScreen({ user, category = "offers" }: { user: MiniAppUserSummary; category?: DiscoverCategory }) {
  const games = useAsync(fetchGamesCatalog, []);
  const entry = (title: string, text: string, path: string) => (
    <Card onClick={() => go(path)} key={path}>
      <strong className="era-discover-title">{title}</strong>
      <p className="era-discover-copy">{text}</p><span className="era-discover-arrow" aria-hidden="true">↗</span>
    </Card>
  );
  // Hidden modules (owner's 2026-12 decision) leave the sub-tabs mostly empty;
  // then the screen is one short list instead of three tabs.
  const hasLeisure = Boolean(user.features.literature) || (games.status === "ready" && games.data.enabled);
  const hasExtras = Boolean(user.features.opportunities || user.features.experts || user.features.era_pro || user.features.rewards || user.features.auctions);
  const showTabs = hasLeisure || hasExtras;
  const tabs = ([["offers", "Возможности"], ["leisure", "Досуг"], ["points", "За баллы"]] as const)
    .filter(([key]) => key !== "leisure" || hasLeisure);
  return <div className="era-page era-discover-page">
      <EditorBlocks screen="discover" />
    {showTabs
      ? <header><MonoLabel>Твоя ЭРА</MonoLabel><h1>Открытия</h1><p className="era-discover-copy">Новые возможности. Время для себя.</p></header>
      : <header><MonoLabel>Твоя ЭРА</MonoLabel><h1>Баллы и сертификат</h1><p className="era-discover-copy">Набери 1000 баллов — получишь сертификат «Участник ЭРА».</p></header>}
    {showTabs && <div className="era-discover-tabs" role="group" aria-label="Разделы открытий">
      {tabs.map(([key, label]) =>
        <button key={key} aria-pressed={category === key} onClick={() => go(key === "offers" ? "discover" : "discover/" + key)}>{label}</button>)}
    </div>}
    {!showTabs && <>
      {user.features.surveys && entry("Твой голос", "Опросы и решения сообщества.", "surveys")}
      {entry("Сертификат и баллы", "Баланс, сертификат «Участник ЭРА» и результаты.", "opportunities")}
      {entry("Рейтинг", "Результаты участников сообщества.", "leaderboard")}
    </>}
    {showTabs && category === "offers" && <>
      {user.features.opportunities && entry("Твоя следующая возможность", "Программы, предложения и участие в новых инициативах.", "opportunities")}
      {user.features.experts && entry("Эксперты", "Профили специалистов, чьи знания помогают создавать проекты.", "experts")}
      {user.features.era_pro && entry("Лидеры ЭРА", "Найди направление, в котором хочешь развиваться.", "era-pro")}
      {user.features.surveys && entry("Твой голос", "Опросы и решения сообщества.", "surveys")}
    </>}
    {showTabs && category === "leisure" && <>
      {user.features.literature && entry("Пять минут для себя", "Литература, истории и вопросы, о которых хочется подумать.", "literature")}
      {games.status === "ready" && games.data.enabled && entry("Давай сыграем", "Квизы, логика и командные игры.", "games")}
      {games.status === "error" && <EmptyState text="Не удалось проверить доступные игры." actionLabel="Повторить" onAction={games.reload} />}
    </>}
    {showTabs && category === "points" && <>
      {user.features.rewards && entry("Каталог", "Выбирай награды за свой вклад.", "rewards")}
      {user.features.auctions && entry("Аукционы", "Участвуй в открытых аукционах ЭРА.", "auctions")}
      {entry("Сертификат и баллы", "Баланс и сертификат «Участник ЭРА» за 1000 баллов.", "opportunities")}
      {entry("Мой вклад", "Баланс, достижения и личные результаты.", "profile")}
      {entry("Рейтинг", "Результаты участников сообщества.", "leaderboard")}
    </>}
  </div>;
}
