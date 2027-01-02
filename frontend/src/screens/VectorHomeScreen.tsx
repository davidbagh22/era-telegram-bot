import { useEffect, useMemo, useState } from "react";
import { acceptDevelopmentConsent, fetchDevelopmentHome } from "../api/development";
import { Card } from "../components/Card";
import { MenuRow } from "../components/MenuRow";
import { MonoLabel } from "../components/MonoLabel";
import { SkeletonCard } from "../components/Skeleton";
import { StatusBanner } from "../components/StatusBanner";
import { useToast } from "../components/Toast";
import { VectorRadar } from "../components/VectorRadar";
import type { DevelopmentHome, VectorDimension } from "../types/development";

const DIMENSION_ORDER: VectorDimension[] = ["energy", "agency", "autonomy", "connection", "direction"];
function monthLabel(value: string | null | undefined): string {
  if (!value) return "Пока нет данных";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("ru-RU", { month: "long", year: "numeric" });
}

export function VectorHomeScreen({
  onNavigate,
  onBack,
}: {
  onNavigate: (route: "checkin" | "assessments" | "history" | "goals" | "privacy") => void;
  onBack?: () => void;
}) {
  const [development, setDevelopment] = useState<DevelopmentHome | null>(null);
  const toast = useToast();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [consentBusy, setConsentBusy] = useState(false);

  async function loadDevelopment() {
    setLoading(true);
    setError(false);
    try {
      setDevelopment(await fetchDevelopmentHome());
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void loadDevelopment(); }, []);

  const dimensions = useMemo(() => {
    if (!development?.profile?.state) return [];
    return DIMENSION_ORDER
      .map((key) => ({ key, value: development.profile?.state[key] }))
      .filter((item): item is { key: VectorDimension; value: number } => typeof item.value === "number");
  }, [development]);

  if (loading) {
    return <div className="era-page" style={{ padding: "1.2rem", display: "grid", gap: "0.8rem" }}>{onBack && <button type="button" onClick={onBack}>← Назад</button>}<SkeletonCard /><SkeletonCard /><SkeletonCard /></div>;
  }
  if (error || !development) {
    return <StatusBanner title="Не удалось открыть «Мой вектор»" description="Проверь соединение и попробуй снова." actionLabel="Повторить" onAction={() => { void loadDevelopment(); }} />;
  }

  if (development.consent_required) {
    return (
      <div className="era-page" style={{ padding: "1.2rem", display: "flex", flexDirection: "column", gap: "0.9rem" }}>
        {onBack && <button type="button" onClick={onBack} style={{ alignSelf: "flex-start" }}>← Назад</button>}
        <Card gradient>
          <MonoLabel tone="violet">Мой вектор</MonoLabel>
          <h1 style={{ margin: "0.35rem 0 0", fontFamily: "var(--era-font-display)", fontSize: "1.7rem" }}>Твой личный маршрут роста</h1>
          <p style={{ margin: "0.5rem 0 0", color: "var(--era-text-secondary)", lineHeight: 1.5 }}>Вектор объединяет цели, активность и личную динамику. Психологические ответы не используются для рейтинга участников.</p>
        </Card>
        <Card>
          <strong>Перед началом</strong>
          <p style={{ color: "var(--era-text-secondary)", lineHeight: 1.5 }}>Ты видишь весь личный профиль. Команда ЭРА получает только разрешённые итоговые показатели и динамику; личные заметки остаются приватными.</p>
          <button type="button" className="era-btn-primary" disabled={consentBusy} onClick={async () => {
            setConsentBusy(true);
            try {
              await acceptDevelopmentConsent(true);
              await loadDevelopment();
            } catch {
              toast.show("Не удалось сохранить согласие. Попробуй ещё раз.", "error");
            } finally {
              setConsentBusy(false);
            }
          }}>{consentBusy ? "Сохраняем…" : "Понятно, продолжить"}</button>
        </Card>
      </div>
    );
  }

  const checkinDone = development.current_checkin?.status === "completed";
  const links: { title: string; value?: string; route: "assessments" | "goals" | "history" | "privacy" }[] = [
    { title: "Все тесты", route: "assessments" },
    { title: "Цель месяца", value: development.current_goal?.title, route: "goals" },
    { title: "История", route: "history" },
    { title: "Данные и приватность", route: "privacy" },
  ];

  return (
    <div className="era-page era-stagger" style={{ padding: "1.15rem 1.15rem var(--era-page-bottom-safe)", display: "flex", flexDirection: "column", gap: "1rem" }}>
      {onBack && <button type="button" onClick={onBack} style={{ alignSelf: "flex-start" }}>← Назад</button>}
      <h1 style={{ margin: 0, fontFamily: "var(--era-font-display)", fontSize: "1.6rem" }}>Мой вектор</h1>

      <Card gradient style={{ display: "grid", gap: "0.8rem" }}>
        {dimensions.length > 0 ? (
          <>
            <VectorRadar
              values={Object.fromEntries(dimensions.map(({ key, value }) => [key, value])) as Partial<Record<VectorDimension, number>>}
              index={development.profile?.index ?? null}
            />
            <p style={{ margin: 0, textAlign: "center", color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>
              Последняя отметка: {monthLabel(development.profile?.last_checkin_at)}
            </p>
          </>
        ) : (
          <p style={{ margin: 0, lineHeight: 1.45 }}>Ответь на несколько вопросов, и здесь появится твоя карта: энергия, действие, самостоятельность, связь и направление.</p>
        )}
        <button type="button" className={checkinDone ? "era-btn-secondary" : "era-btn-primary"} onClick={() => onNavigate("checkin")}>
          {checkinDone ? "Посмотреть результат месяца" : "Отметиться за этот месяц"}
        </button>
      </Card>

      <Card style={{ padding: 0, overflow: "hidden" }}>
        {links.map((item, index) => <MenuRow key={item.route} title={item.title} value={item.value} first={index === 0} onClick={() => onNavigate(item.route)} />)}
      </Card>
    </div>
  );
}
