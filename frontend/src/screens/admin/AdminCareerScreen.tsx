import { useCallback, useEffect, useState } from "react";
import {
  downloadAdminCareerEvidence,
  fetchAdminCareerItems,
  fetchAdminRecommendations,
  renderAdminManualCertificates,
  reviewAdminCareerItem,
  reviewAdminRecommendation,
  type ManualCertificateFile,
} from "../../api/career";
import { Card } from "../../components/Card";
import { EmptyState } from "../../components/EmptyState";
import { SkeletonCard } from "../../components/Skeleton";
import { StatusBanner } from "../../components/StatusBanner";
import { useToast } from "../../components/Toast";
import type { AdminCareerItem, AdminRecommendation } from "../../types/career";
import { yerevanTodayIso } from "../../utils/feedDate";
import { safeEvidenceUrl } from "../../utils/safeEvidenceUrl";

function openBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.target = "_blank";
  link.rel = "noreferrer";
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function downloadBase64Pdf(file: ManualCertificateFile) {
  const binary = atob(file.pdf_base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  openBlob(new Blob([bytes], { type: "application/pdf" }), file.filename);
}

function parseRecipientLines(raw: string): string[] {
  const seen = new Set<string>();
  const names: string[] = [];
  for (const line of raw.split(/\n|;/)) {
    const name = line.trim().replace(/\s+/g, " ");
    if (!name) continue;
    const key = name.toLocaleLowerCase("ru-RU");
    if (seen.has(key)) continue;
    seen.add(key);
    names.push(name);
  }
  return names;
}

function SafeEvidenceLink({ url }: { url: string | null }) {
  const href = safeEvidenceUrl(url);
  return href ? <a href={href} target="_blank" rel="noopener noreferrer">Открыть источник ↗</a> : null;
}

export function AdminCareerScreen() {
  const [items, setItems] = useState<AdminCareerItem[]>([]);
  const [recommendations, setRecommendations] = useState<AdminRecommendation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [comments, setComments] = useState<Record<number, string>>({});
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [reason, setReason] = useState("");
  const [eventDate, setEventDate] = useState(() => yerevanTodayIso());
  const [recipientsRaw, setRecipientsRaw] = useState("");
  const [manualFiles, setManualFiles] = useState<ManualCertificateFile[]>([]);
  const toast = useToast();

  const refresh = useCallback(async () => {
    try {
      const [nextItems, nextRecommendations] = await Promise.all([
        fetchAdminCareerItems(),
        fetchAdminRecommendations(),
      ]);
      setItems(nextItems);
      setRecommendations(nextRecommendations);
      setDrafts((prev) => {
        const next = { ...prev };
        for (const request of nextRecommendations) {
          if (next[request.id] === undefined) next[request.id] = request.draft_text;
        }
        return next;
      });
      setError(false);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const reviewItem = async (item: AdminCareerItem, decision: "approve" | "reject") => {
    const key = `item-${item.id}`;
    setBusy(key);
    try {
      await reviewAdminCareerItem(item.id, decision, comments[item.id]);
      await refresh();
      toast.show(decision === "approve" ? "Достижение подтверждено" : "Возвращено участнику", "success");
    } catch {
      toast.show("Не удалось сохранить решение", "error");
    } finally {
      setBusy(null);
    }
  };

  const reviewRecommendation = async (request: AdminRecommendation, decision: "approve" | "reject") => {
    const key = `rec-${request.id}`;
    setBusy(key);
    try {
      await reviewAdminRecommendation(request.id, decision, drafts[request.id], comments[request.id]);
      await refresh();
      toast.show(decision === "approve" ? "Официальное письмо утверждено" : "Запрос отклонён", "success");
    } catch {
      toast.show("Не удалось сохранить решение", "error");
    } finally {
      setBusy(null);
    }
  };

  const generateManual = async () => {
    const recipients = parseRecipientLines(recipientsRaw);
    if (reason.trim().length < 2) {
      toast.show("Укажите, за что выдаётся сертификат", "error");
      return;
    }
    if (!eventDate) {
      toast.show("Укажите дату", "error");
      return;
    }
    if (recipients.length === 0) {
      toast.show("Добавьте хотя бы одно ФИО", "error");
      return;
    }
    if (recipients.length > 20) {
      toast.show("За один раз — не больше 20 получателей", "error");
      return;
    }
    setBusy("manual-certs");
    try {
      const result = await renderAdminManualCertificates({
        event_title: reason.trim(),
        event_date: eventDate,
        recipients,
      });
      setManualFiles(result.files);
      for (const file of result.files) downloadBase64Pdf(file);
      toast.show(
        result.count === 1 ? "Сертификат скачан" : `Скачано сертификатов: ${result.count}`,
        "success",
      );
    } catch {
      toast.show("Не удалось сформировать PDF", "error");
    } finally {
      setBusy(null);
    }
  };

  if (loading) return <div style={{ display: "grid", gap: "0.75rem" }}><SkeletonCard /><SkeletonCard /></div>;
  if (error) return <StatusBanner title="Не удалось загрузить проверки" description="Проверьте права на проверку портфолио и обновите страницу." />;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      <StatusBanner
        tone="status"
        title="Письма и портфолио"
        description="Здесь проверка достижений, рекомендательных писем и ручной PDF. Выдача сертификатов участникам прошедшего мероприятия — на карточке события → «Выдать сертификаты участникам»."
      />
      <section>
        <div style={{ marginBottom: "0.75rem" }}>
          <h2 style={{ margin: 0, fontSize: "var(--era-text-xl)" }}>Сертификат вручную</h2>
          <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-muted)" }}>
            Шаг 1. Сформируйте PDF на кремовом бланке для одного или нескольких ФИО. Файлы скачиваются здесь; в базу и Telegram ничего не уходит.
          </p>
        </div>
        <Card>
          <label style={{ display: "grid", gap: "0.35rem" }}>
            <span style={{ fontWeight: 700 }}>За что</span>
            <input
              type="text"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="Название мероприятия или формулировка"
              maxLength={240}
            />
          </label>
          <label style={{ display: "grid", gap: "0.35rem", marginTop: "0.75rem" }}>
            <span style={{ fontWeight: 700 }}>Дата</span>
            <input type="date" value={eventDate} onChange={(event) => setEventDate(event.target.value)} />
          </label>
          <label style={{ display: "grid", gap: "0.35rem", marginTop: "0.75rem" }}>
            <span style={{ fontWeight: 700 }}>Получатели (ФИО)</span>
            <textarea
              rows={5}
              value={recipientsRaw}
              onChange={(event) => setRecipientsRaw(event.target.value)}
              placeholder={"По одному ФИО на строку\nБагдасарян Давид Саргисович"}
              style={{ width: "100%" }}
            />
          </label>
          <button
            type="button"
            className="era-btn-primary"
            disabled={busy !== null}
            onClick={() => void generateManual()}
            style={{ marginTop: "0.85rem" }}
          >
            {busy === "manual-certs" ? "Формируем…" : "Сформировать и скачать PDF"}
          </button>
          {manualFiles.length > 0 && (
            <div style={{ marginTop: "0.85rem", display: "grid", gap: "0.4rem" }}>
              <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)" }}>
                Готово: {manualFiles.length}. Можно скачать снова:
              </p>
              {manualFiles.map((file) => (
                <button
                  key={file.document_number}
                  type="button"
                  disabled={busy !== null}
                  onClick={() => downloadBase64Pdf(file)}
                  style={{ textAlign: "left" }}
                >
                  {file.full_name} · {file.document_number}
                </button>
              ))}
            </div>
          )}
        </Card>
      </section>

      <section>
        <div style={{ marginBottom: "0.75rem" }}>
          <h2 style={{ margin: 0, fontSize: "var(--era-text-xl)" }}>Достижения на проверке</h2>
          <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-muted)" }}>Шаг 2. Подтверждение ЭРА ставится только после проверки файла или источника.</p>
        </div>
        {items.length === 0 ? <EmptyState text="Нет достижений, ожидающих проверки." /> : (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            {items.map((item) => (
              <Card key={item.id}>
                <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)", fontWeight: 800 }}>{item.user_name}</p>
                <h3 style={{ margin: "0.25rem 0 0" }}>{item.title}</h3>
                {item.organization && <p style={{ margin: "0.25rem 0 0", color: "var(--era-text-muted)" }}>{item.organization}</p>}
                {item.description && <p style={{ margin: "0.65rem 0 0" }}>{item.description}</p>}
                <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginTop: "0.75rem" }}>
                  {item.has_file && (
                    <button type="button" disabled={busy !== null} onClick={() => void (async () => {
                      try { openBlob(await downloadAdminCareerEvidence(item.id), item.file_name || "evidence"); }
                      catch { toast.show("Не удалось открыть файл", "error"); }
                    })()}>Открыть файл</button>
                  )}
                  <SafeEvidenceLink url={item.url} />
                </div>
                <textarea
                  rows={2}
                  placeholder="Комментарий участнику (особенно при отказе)"
                  value={comments[item.id] ?? ""}
                  onChange={(event) => setComments((prev) => ({ ...prev, [item.id]: event.target.value }))}
                  style={{ width: "100%", marginTop: "0.75rem" }}
                />
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem", marginTop: "0.65rem" }}>
                  <button type="button" disabled={busy !== null} onClick={() => void reviewItem(item, "reject")} style={{ color: "var(--era-error)" }}>Не подтверждать</button>
                  <button type="button" className="era-btn-primary" disabled={busy !== null} onClick={() => void reviewItem(item, "approve")}>✓ Подтвердить ЭРА</button>
                </div>
              </Card>
            ))}
          </div>
        )}
      </section>

      <section>
        <div style={{ marginBottom: "0.75rem" }}>
          <h2 style={{ margin: 0, fontSize: "var(--era-text-xl)" }}>Официальные рекомендации</h2>
          <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-muted)" }}>Шаг 3. Текст подготовлен из подтверждённых фактов. Перед выдачей его можно отредактировать.</p>
        </div>
        {recommendations.length === 0 ? <EmptyState text="Нет рекомендаций, ожидающих утверждения." /> : (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            {recommendations.map((request) => (
              <Card key={request.id}>
                <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)", fontWeight: 800 }}>{request.user_name} · {request.purpose}</p>
                <textarea
                  rows={10}
                  value={drafts[request.id] ?? request.draft_text}
                  onChange={(event) => setDrafts((prev) => ({ ...prev, [request.id]: event.target.value }))}
                  style={{ width: "100%", marginTop: "0.7rem" }}
                />
                <textarea
                  rows={2}
                  placeholder="Комментарий при отклонении"
                  value={comments[request.id] ?? ""}
                  onChange={(event) => setComments((prev) => ({ ...prev, [request.id]: event.target.value }))}
                  style={{ width: "100%", marginTop: "0.65rem" }}
                />
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem", marginTop: "0.65rem" }}>
                  <button type="button" disabled={busy !== null} onClick={() => void reviewRecommendation(request, "reject")} style={{ color: "var(--era-error)" }}>Отклонить</button>
                  <button type="button" className="era-btn-primary" disabled={busy !== null} onClick={() => void reviewRecommendation(request, "approve")}>Утвердить письмо</button>
                </div>
              </Card>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
