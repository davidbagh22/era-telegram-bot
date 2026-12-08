import { useCallback, useEffect, useMemo, useState } from "react";
import { describeActionError } from "../../../api/client";
import {
  changePostEventCertificateSelection,
  confirmPostEventCertificates,
  fetchPostEventCertificateDelivery,
  fetchPostEventCertificates,
  type PostEventCertificateConfirmResult,
  type PostEventCertificateDelivery,
  type PostEventCertificateReview,
} from "../../../api/postEventCertificates";
import { AdminBackButton, AdminSectionHeader } from "../../../components/AdminSection";
import { Card } from "../../../components/Card";
import { EmptyState } from "../../../components/EmptyState";
import { StatusBadge } from "../../../components/StatusBadge";
import { registrationStatusHelp, registrationStatusLabel } from "../registrationStatus";

interface EventCertificatesPanelProps {
  eventId: number;
  onBack: () => void;
}

type Step = "list" | "confirm" | "done";

export function EventCertificatesPanel({ eventId, onBack }: EventCertificatesPanelProps) {
  const [review, setReview] = useState<PostEventCertificateReview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState<Step>("list");
  const [result, setResult] = useState<PostEventCertificateConfirmResult | null>(null);
  const [delivery, setDelivery] = useState<PostEventCertificateDelivery | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setReview(await fetchPostEventCertificates(eventId));
    } catch (err) {
      setError(describeActionError(err));
    }
  }, [eventId]);

  useEffect(() => {
    void load();
  }, [load]);

  const selectedPeople = useMemo(
    () => (review?.candidates ?? []).filter((person) => person.selected),
    [review],
  );

  const mutate = async (mode: "toggle" | "all" | "none" | "attended", userId?: number) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      setReview(await changePostEventCertificateSelection(eventId, mode, userId));
    } catch (err) {
      setError(describeActionError(err));
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    if (!review || busy) return;
    setBusy(true);
    setError(null);
    try {
      const next = await confirmPostEventCertificates(eventId, review.rev);
      setResult(next);
      setStep("done");
      try {
        setDelivery(await fetchPostEventCertificateDelivery(eventId));
      } catch {
        setDelivery(null);
      }
      await load();
    } catch (err) {
      setError(describeActionError(err));
      setStep("list");
      await load();
    } finally {
      setBusy(false);
    }
  };

  if (error && !review) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        <AdminBackButton label="К мероприятию" onClick={onBack} />
        <EmptyState text={error} />
        <button type="button" onClick={() => void load()}>Повторить</button>
      </div>
    );
  }

  if (!review) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        <AdminBackButton label="К мероприятию" onClick={onBack} />
        <p style={{ color: "var(--era-text-muted)", margin: 0 }}>Загружаем список для выдачи…</p>
      </div>
    );
  }

  if (step === "confirm") {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }} data-testid="event-certs-confirm">
        <AdminBackButton label="Назад к выбору" onClick={() => setStep("list")} />
        <AdminSectionHeader
          title="Подтвердить выдачу"
          description="Каждый выбранный получит PDF в чат с ботом; документ появится в профиле. Повторное подтверждение второй раз не отправит."
        />
        <Card>
          <strong>{review.event_title}</strong>
          <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-muted)", fontSize: "0.875rem" }}>
            Выбрано: {selectedPeople.length}
          </p>
          <ul style={{ margin: "0.75rem 0 0", paddingLeft: "1.1rem" }}>
            {selectedPeople.slice(0, 20).map((person) => (
              <li key={person.user_id}>{person.name}</li>
            ))}
            {selectedPeople.length > 20 && <li>… и ещё {selectedPeople.length - 20}</li>}
          </ul>
        </Card>
        {error && <p role="alert" style={{ color: "var(--era-error)", margin: 0 }}>{error}</p>}
        <button type="button" className="era-btn-primary" disabled={busy || selectedPeople.length === 0} onClick={() => void confirm()}>
          {busy ? "Выдаём…" : `Подтвердить выдачу (${selectedPeople.length})`}
        </button>
      </div>
    );
  }

  if (step === "done" && result) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }} data-testid="event-certs-done">
        <AdminBackButton label="К мероприятию" onClick={onBack} />
        <AdminSectionHeader
          title="Выдача подтверждена"
          description="PDF уходят участникам в фоне по одному разу. Массовой повторной отправки нет."
        />
        <Card>
          <p style={{ margin: 0 }}>Выдано сейчас: {result.issued.length}</p>
          {result.already.length > 0 && (
            <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-muted)" }}>
              Уже были раньше: {result.already.length}
            </p>
          )}
          {result.skipped.length > 0 && (
            <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-muted)" }}>
              Пропущено: {result.skipped.length}
            </p>
          )}
          {delivery && (
            <p style={{ margin: "0.75rem 0 0", fontSize: "0.875rem", color: "var(--era-text-secondary)" }}>
              Статус отправки · доставлено {delivery.sent} · в очереди {delivery.pending}
              {delivery.attention.length > 0 ? ` · внимание: ${delivery.attention.length}` : ""}
            </p>
          )}
        </Card>
        <button type="button" onClick={() => { setStep("list"); setResult(null); void load(); }}>
          Вернуться к списку
        </button>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }} data-testid="event-certs-panel">
      <AdminBackButton label="К мероприятию" onClick={onBack} />
      <AdminSectionHeader
        title="Выдать сертификаты участникам"
        description={`Мероприятие: ${review.event_title}`}
      />
      <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "0.875rem", lineHeight: 1.45 }}>
        {review.helper}
      </p>
      <p style={{ margin: 0, color: "var(--era-text-secondary)", fontSize: "0.8rem" }}>
        Это выдача по событию, не раздел «Письма и портфолио».
      </p>

      {!review.ready && (
        <Card>
          <strong>Пока недоступно</strong>
          <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-muted)", fontSize: "0.875rem" }}>
            {review.reason ?? "Выдача откроется позже."}
          </p>
        </Card>
      )}

      {error && <p role="alert" style={{ color: "var(--era-error)", margin: 0 }}>{error}</p>}

      {review.ready && (
        <>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
            <button type="button" disabled={busy} onClick={() => void mutate("attended")}>Только отметившиеся</button>
            <button type="button" disabled={busy} onClick={() => void mutate("all")}>Выбрать всех</button>
            <button type="button" disabled={busy} onClick={() => void mutate("none")}>Снять все</button>
          </div>
          <p style={{ margin: 0, fontSize: "0.8125rem", color: "var(--era-text-muted)" }}>
            Выбрано сейчас: {review.selected_count}
          </p>
          {review.candidates.length === 0 && <EmptyState text="Участников для выдачи нет." />}
          {review.candidates.map((person) => {
            const locked = !person.selectable;
            const mark = person.certificate_status === "issued"
              ? "выдан"
              : person.certificate_status === "revoked"
                ? "отозван"
                : !person.eligible
                  ? "недоступен"
                  : person.attended
                    ? "был"
                    : person.no_show
                      ? "не был"
                      : registrationStatusLabel(person.status);
            return (
              <Card key={person.user_id} style={{ padding: "0.75rem 0.85rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", alignItems: "flex-start" }}>
                  <div style={{ minWidth: 0 }}>
                    <strong style={{ display: "block", overflowWrap: "anywhere" }}>{person.name}</strong>
                    <p style={{ margin: "0.25rem 0 0", color: "var(--era-text-muted)", fontSize: "0.78rem" }}>
                      {mark}
                      {" · "}
                      {registrationStatusHelp(person.status)}
                    </p>
                  </div>
                  {locked ? (
                    <StatusBadge label={person.certificate_status === "issued" ? "Уже выдан" : "Недоступен"} tone="neutral" />
                  ) : (
                    <button
                      type="button"
                      aria-pressed={person.selected}
                      disabled={busy}
                      className={person.selected ? "era-btn-primary" : undefined}
                      onClick={() => void mutate("toggle", person.user_id)}
                      data-testid={`event-cert-toggle-${person.user_id}`}
                    >
                      {person.selected ? "Выбран" : "Выбрать"}
                    </button>
                  )}
                </div>
              </Card>
            );
          })}
          <button
            type="button"
            className="era-btn-primary"
            disabled={busy || selectedPeople.length === 0}
            onClick={() => setStep("confirm")}
            data-testid="event-certs-go-confirm"
          >
            Выдать выбранным ({selectedPeople.length})
          </button>
        </>
      )}
    </div>
  );
}
