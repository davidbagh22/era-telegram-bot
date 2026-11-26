import { useCallback, useEffect, useMemo, useState } from "react";
import {
  createCareerItem,
  deleteCareerItem,
  downloadCareerResume,
  sendCareerResume,
  downloadOfficialRecommendation,
  sendOfficialRecommendation,
  fetchCareerDashboard,
  requestOfficialRecommendation,
  submitCareerVerification,
  updateCareerItem,
  updateCareerProfile,
  uploadCareerEvidence,
  fetchCertificates,
  downloadCertificate,
  sendCertificate,
  fetchResumeAttachments,
  ResumeAttachmentError,
  type IssuedCertificate,
  type ResumeAttachmentFailure,
  type ResumeAttachmentsPreview,
} from "../api/career";
import { ActionCell } from "../components/ActionCell";
import { BottomSheet } from "../components/BottomSheet";
import { Card } from "../components/Card";
import { EmptyState } from "../components/EmptyState";
import { SkeletonCard } from "../components/Skeleton";
import { StatusBanner } from "../components/StatusBanner";
import { useToast } from "../components/Toast";
import { safeEvidenceUrl } from "../utils/safeEvidenceUrl";
import type {
  CareerDashboard,
  CareerItemPayload,
  CareerPortfolioItem,
  CareerPurpose,
} from "../types/career";

const ITEM_TYPES: Array<{ value: string; label: string }> = [
  { value: "education", label: "Образование" },
  { value: "work", label: "Опыт работы" },
  { value: "internship", label: "Стажировка" },
  { value: "project", label: "Личный проект" },
  { value: "achievement", label: "Достижение / конкурс" },
  { value: "award", label: "Награда" },
  { value: "certificate", label: "Сертификат" },
  { value: "course", label: "Курс" },
  { value: "publication", label: "Публикация" },
  { value: "speech", label: "Выступление" },
  { value: "volunteer", label: "Волонтёрство вне ЭРА" },
  { value: "other", label: "Другое" },
];

const STATUS_META: Record<string, { label: string; mark: string }> = {
  self_reported: { label: "Добавлено участником", mark: "•" },
  pending: { label: "На проверке", mark: "◌" },
  verified: { label: "Подтверждено ЭРА", mark: "✓" },
  rejected: { label: "Нужно уточнить", mark: "!" },
  revoked: { label: "Отозвано", mark: "!" },
};

const EMPTY_FORM: CareerItemPayload = {
  item_type: "achievement",
  title: "",
  organization: "",
  description: "",
  issued_at: null,
  url: "",
  include_in_resume: true,
};

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function attachmentSummary(attached: number, skipped: number): string {
  if (attached > 0) return `. Приложено документов: ${attached}`;
  return skipped > 0 ? ". Без вложений — по вашему выбору" : "";
}

const ATTACHMENT_REASON_LABEL: Record<string, string> = {
  hidden: "скрыт из резюме",
  revoked: "отозван, не прикладывается",
  rejected: "отклонён, не прикладывается",
  unsupported_format: "формат не поддерживается (нужен PDF или фото)",
};

function Counter({ value, label }: { value: number; label: string }) {
  return (
    <Card style={{ padding: "0.9rem", minWidth: 0 }}>
      <strong style={{ display: "block", fontSize: "var(--era-text-2xl)" }}>{value}</strong>
      <span style={{ color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)" }}>{label}</span>
    </Card>
  );
}

function ItemCard({
  item,
  busy,
  onUpload,
  onVerify,
  onToggleResume,
  onDelete,
}: {
  item: CareerPortfolioItem;
  busy: boolean;
  onUpload: (file: File) => void;
  onVerify: () => void;
  onToggleResume: () => void;
  onDelete: () => void;
}) {
  const status = STATUS_META[item.status] ?? STATUS_META.self_reported;
  const canEdit = !["verified", "revoked"].includes(item.status);
  const evidenceUrl = safeEvidenceUrl(item.url);
  const canVerify = canEdit && item.status !== "pending" && (item.has_file || Boolean(evidenceUrl));
  return (
    <Card>
      <div style={{ display: "flex", justifyContent: "space-between", gap: "0.75rem", alignItems: "flex-start", flexWrap: "wrap" }}>
        <div style={{ minWidth: 0 }}>
          <strong style={{ overflowWrap: "anywhere" }}>{item.title}</strong>
          {(item.organization || item.issued_at) && (
            <p style={{ margin: "0.25rem 0 0", color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>
              {[item.organization, item.issued_at].filter(Boolean).join(" · ")}
            </p>
          )}
        </div>
        <span style={{ maxWidth: "100%", overflowWrap: "anywhere", fontSize: "var(--era-text-xs)", fontWeight: 800, color: item.status === "verified" ? "var(--era-success)" : "var(--era-text-muted)" }}>
          {status.mark} {status.label}
        </span>
      </div>
      {item.description && <p style={{ margin: "0.75rem 0 0", color: "var(--era-text-muted)" }}>{item.description}</p>}
      {item.admin_comment && (
        <p style={{ margin: "0.65rem 0 0", fontSize: "var(--era-text-sm)" }}>Комментарий ЭРА: {item.admin_comment}</p>
      )}
      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginTop: "0.8rem" }}>
        {item.has_file && <span style={{ fontSize: "var(--era-text-xs)", color: "var(--era-text-muted)" }}>📎 {item.file_name || "Документ"}</span>}
        {evidenceUrl && <a href={evidenceUrl} target="_blank" rel="noopener noreferrer" style={{ fontSize: "var(--era-text-xs)", overflowWrap: "anywhere" }}>Открыть ссылку ↗</a>}
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: "0.55rem", marginTop: "0.9rem" }}>
        <label style={{ display: "flex", alignItems: "center", gap: "0.55rem", fontSize: "var(--era-text-sm)" }}>
          <input type="checkbox" checked={item.include_in_resume} disabled={!canEdit || busy} onChange={onToggleResume} />
          Добавлять в резюме
        </label>
        {canEdit && (
          <label style={{ display: "inline-flex", alignItems: "center", justifyContent: "center", minHeight: 40, border: "1px solid var(--era-border)", borderRadius: "var(--era-radius-control)", cursor: busy ? "default" : "pointer", opacity: busy ? 0.6 : 1 }}>
            {item.has_file ? "Заменить подтверждение" : "Прикрепить подтверждение"}
            <input
              type="file"
              accept=".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx"
              disabled={busy}
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) onUpload(file);
                event.currentTarget.value = "";
              }}
              style={{ display: "none" }}
            />
          </label>
        )}
        {canVerify && (
          <button type="button" className="era-btn-primary" disabled={busy} onClick={onVerify}>Отправить на подтверждение ЭРА</button>
        )}
        {item.status === "pending" && (
          <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)" }}>Редактирование вернёт запись из проверки. Дождитесь решения или обновите данные.</p>
        )}
        {canEdit && item.status !== "pending" && (
          <button type="button" disabled={busy} onClick={onDelete} style={{ color: "var(--era-error)" }}>Удалить запись</button>
        )}
      </div>
    </Card>
  );
}

export function CareerPortfolioScreen({ onBack }: { onBack: () => void }) {
  const [data, setData] = useState<CareerDashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [exportMode, setExportMode] = useState<"download" | "send">("download");
  const [resumeMode, setResumeMode] = useState<"resume" | "portfolio">("portfolio");
  const [attachments, setAttachments] = useState<ResumeAttachmentsPreview | null>(null);
  const [attachmentsError, setAttachmentsError] = useState(false);
  const [attachmentsLoading, setAttachmentsLoading] = useState(false);
  const [attachOn, setAttachOn] = useState(false);
  const [attachFailures, setAttachFailures] = useState<ResumeAttachmentFailure[]>([]);
  const [form, setForm] = useState<CareerItemPayload>(EMPTY_FORM);
  const [profileDraft, setProfileDraft] = useState({ headline: "", about: "", languages: "", skills: "" });
  const [exportDraft, setExportDraft] = useState({ headline: "", about: "", skills: "", languages: "" });
  const purpose: CareerPurpose = "universal";
  const [busyId, setBusyId] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [sendingResume, setSendingResume] = useState(false);
  const [sendingCertId, setSendingCertId] = useState<number | null>(null);
  const [sendingRecommendation, setSendingRecommendation] = useState(false);
  const toast = useToast();
  const [certificates, setCertificates] = useState<IssuedCertificate[]>([]);
  const [certificateError, setCertificateError] = useState(false);
  const loadCertificates = useCallback(() => {
    fetchCertificates().then((rows) => { setCertificates(rows); setCertificateError(false); })
      .catch(() => setCertificateError(true));
  }, []);
  useEffect(loadCertificates, [loadCertificates]);

  const refresh = useCallback(async () => {
    try {
      const next = await fetchCareerDashboard();
      setData(next);
      const languagesText = next.profile.languages.map((item) => `${item.name}${item.level ? ` — ${item.level}` : ""}`).join("\n");
      const skillsText = (next.profile.skills ?? []).join(", ");
      setProfileDraft({
        headline: next.profile.headline,
        about: next.profile.about,
        languages: languagesText,
        skills: skillsText,
      });
      setExportDraft({
        headline: next.profile.headline,
        about: next.profile.about,
        languages: languagesText,
        skills: skillsText,
      });
      setError(false);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const grouped = useMemo(() => {
    const result = new Map<string, CareerPortfolioItem[]>();
    for (const item of data?.items ?? []) {
      const label = ITEM_TYPES.find((option) => option.value === item.item_type)?.label ?? "Другое";
      result.set(label, [...(result.get(label) ?? []), item]);
    }
    return [...result.entries()];
  }, [data?.items]);

  const createItem = async () => {
    if (!form.title.trim()) {
      toast.show("Добавьте название результата", "error");
      return;
    }
    setSaving(true);
    try {
      await createCareerItem(form);
      setForm(EMPTY_FORM);
      setAddOpen(false);
      await refresh();
      toast.show("Добавлено в портфолио", "success");
    } catch {
      toast.show("Не удалось добавить запись", "error");
    } finally {
      setSaving(false);
    }
  };

  const parseLanguages = (raw: string) =>
    raw
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean)
      .map((line) => {
        const [name, ...rest] = line.split("—");
        return { name: name.trim(), level: rest.join("—").trim() };
      });

  const parseSkills = (raw: string) =>
    raw
      .split(/[,;\n]/)
      .map((item) => item.trim())
      .filter(Boolean)
      .slice(0, 20);

  const saveProfile = async () => {
    setSaving(true);
    try {
      await updateCareerProfile({
        headline: profileDraft.headline,
        about: profileDraft.about,
        languages: parseLanguages(profileDraft.languages),
        skills: parseSkills(profileDraft.skills),
      });
      setProfileOpen(false);
      await refresh();
      toast.show("Профессиональный профиль обновлён", "success");
    } catch {
      toast.show("Не удалось сохранить профиль", "error");
    } finally {
      setSaving(false);
    }
  };

  const loadAttachments = useCallback(async (resetToggle: boolean) => {
    setAttachmentsLoading(true);
    try {
      const preview = await fetchResumeAttachments();
      setAttachments(preview);
      setAttachmentsError(false);
      setAttachOn((prev) => (resetToggle ? preview.default_attach : prev && preview.selected_count > 0));
    } catch {
      setAttachments(null);
      setAttachmentsError(true);
      setAttachOn(false);
    } finally {
      setAttachmentsLoading(false);
    }
  }, []);

  const toggleAttachmentVisibility = async (itemId: number, visible: boolean) => {
    try {
      await updateCareerItem(itemId, { include_in_resume: visible });
      await loadAttachments(false);
    } catch {
      toast.show("Не удалось изменить настройку документа", "error");
    }
  };

  const openExportInterview = (mode: "download" | "send") => {
    setExportMode(mode);
    setAttachFailures([]);
    void loadAttachments(true);
    setExportDraft({
      headline: profileDraft.headline,
      about: profileDraft.about,
      languages: profileDraft.languages,
      skills: profileDraft.skills,
    });
    setExportOpen(true);
  };

  const actOnItem = async (itemId: number, action: () => Promise<unknown>, success: string) => {
    setBusyId(itemId);
    try {
      await action();
      await refresh();
      toast.show(success, "success");
    } catch (err) {
      const message = err instanceof Error && err.message === "evidence_required"
        ? "Сначала прикрепите файл или ссылку"
        : "Не удалось выполнить действие";
      toast.show(message, "error");
    } finally {
      setBusyId(null);
    }
  };

  const confirmExportInterview = async (skip: string[] = []) => {
    if (attachmentsLoading) return;
    const busy = exportMode === "send" ? setSendingResume : setDownloading;
    busy(true);
    try {
      await updateCareerProfile({
        headline: exportDraft.headline,
        about: exportDraft.about,
        languages: parseLanguages(exportDraft.languages),
        skills: parseSkills(exportDraft.skills),
      });
      setProfileDraft({ ...exportDraft });
      const options = { attach: attachOn, skip };
      let summary = "";
      if (exportMode === "send") {
        const result = await sendCareerResume(purpose, resumeMode, options);
        summary = attachmentSummary(result.manifest?.attached.length ?? 0, skip.length);
        toast.show(`PDF отправлен в чат с ботом${summary}`, "success");
      } else {
        const filename = resumeMode === "resume" ? "Резюме_ЭРА.pdf" : "Портфолио_ЭРА.pdf";
        const result = await downloadCareerResume(purpose, resumeMode, options);
        saveBlob(result.blob, filename);
        summary = attachmentSummary(result.manifest?.attached.length ?? 0, skip.length);
        toast.show(`Резюме готово${summary}`, "success");
      }
      setAttachFailures([]);
      setExportOpen(false);
      await refresh();
    } catch (err) {
      if (err instanceof ResumeAttachmentError) {
        setAttachFailures(err.failed);
      } else {
        toast.show(exportMode === "send" ? "Не удалось отправить PDF. Попробуйте ещё раз." : "Не удалось сформировать резюме", "error");
      }
    } finally {
      busy(false);
    }
  };

  const requestRecommendation = async () => {
    setSaving(true);
    try {
      await requestOfficialRecommendation(purpose);
      await refresh();
      toast.show("Запрос отправлен на утверждение", "success");
    } catch {
      toast.show("Не удалось отправить запрос", "error");
    } finally {
      setSaving(false);
    }
  };

  const downloadRecommendation = async () => {
    const recommendation = data?.official_recommendation;
    if (!recommendation?.can_download) return;
    setDownloading(true);
    try {
      saveBlob(await downloadOfficialRecommendation(recommendation.id), `${recommendation.document_number ?? "ERA_recommendation"}.pdf`);
    } catch {
      toast.show("Не удалось скачать рекомендацию", "error");
    } finally {
      setDownloading(false);
    }
  };

  const sendRecommendationToChat = async () => {
    const recommendation = data?.official_recommendation;
    if (!recommendation?.can_download) return;
    setSendingRecommendation(true);
    try {
      await sendOfficialRecommendation(recommendation.id);
      toast.show("Письмо отправлено в чат с ботом", "success");
    } catch {
      toast.show("Не удалось отправить письмо в Telegram", "error");
    } finally {
      setSendingRecommendation(false);
    }
  };

  const sendCertificateToChat = async (cert: IssuedCertificate) => {
    setSendingCertId(cert.id);
    try {
      await sendCertificate(cert.id);
      toast.show("Сертификат отправлен в чат с ботом", "success");
    } catch {
      toast.show("Не удалось отправить сертификат в Telegram", "error");
    } finally {
      setSendingCertId(null);
    }
  };

  if (loading) {
    return <div className="era-page" style={{ padding: "1.25rem", display: "grid", gap: "1rem" }}><SkeletonCard /><SkeletonCard /><SkeletonCard /></div>;
  }
  if (error || !data) {
    return <div className="era-page" style={{ padding: "1.25rem" }}><button type="button" onClick={onBack}>← Назад</button><StatusBanner title="Не удалось открыть портфолио" description="Обновите страницу и попробуйте снова." /></div>;
  }

  return (
    <div className="era-page era-stagger" style={{ padding: "1.25rem", display: "flex", flexDirection: "column", gap: "1rem", minWidth: 0 }}>
      <button type="button" onClick={onBack} style={{ alignSelf: "flex-start" }}>← Профиль</button>

      {certificateError && <button type="button" onClick={loadCertificates}>Не удалось загрузить сертификаты. Повторить</button>}
      {certificates.length > 0 && <section aria-label="Сертификаты ЭРА">
        <h2>Сертификаты ЭРА</h2>
        <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
          {certificates.map((cert) => (
            <Card key={cert.id}>
              <div style={{ display: "flex", flexDirection: "column", gap: "0.55rem" }}>
                <div>
                  <strong>{cert.title}</strong>
                  <div style={{ fontSize: "var(--era-text-xs)", color: "var(--era-text-muted)", marginTop: "0.15rem" }}>
                    {cert.number} • {cert.status === "revoked" ? "Отозван" : "Выдан"}
                  </div>
                </div>
                <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="era-btn-primary"
                    disabled={sendingCertId === cert.id}
                    onClick={() => void sendCertificateToChat(cert)}
                  >
                    {sendingCertId === cert.id ? "Отправляем…" : "Отправить в Telegram"}
                  </button>
                  <button
                    type="button"
                    className="era-btn-secondary"
                    onClick={() => {
                      void downloadCertificate(cert.id)
                        .then((blob) => saveBlob(blob, `${cert.number}.pdf`))
                        .catch(() => toast.show("Не удалось скачать сертификат", "error"));
                    }}
                  >
                    Скачать PDF
                  </button>
                </div>
              </div>
            </Card>
          ))}
        </div>
      </section>}

      <Card gradient>
        <p style={{ margin: "0 0 0.3rem", color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)", fontWeight: 800, textTransform: "uppercase" }}>Профессиональный профиль</p>
        <h1 style={{ margin: 0, fontFamily: "var(--era-font-display)", fontSize: "var(--era-text-2xl)" }}>Моё портфолио</h1>
        <p style={{ margin: "0.5rem 0 0", color: "var(--era-text-muted)" }}>Всё, что ты сделал. Всё, что можешь показать.</p>
      </Card>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.7rem" }}>
        <Counter value={data.counts.confirmed} label="подтверждено" />
        <Counter value={data.counts.added_by_me} label="добавлено мной" />
        <Counter value={data.counts.pending} label="на проверке" />
        <Counter value={data.counts.evidence_files} label="файлов" />
      </div>

      <button type="button" className="era-btn-primary" onClick={() => setAddOpen(true)}>＋ Добавить результат</button>
      <ActionCell title="Профессиональный профиль" description={data.profile.headline || "Добавьте позиционирование, кратко о себе и языки"} meta="Редактировать" onClick={() => setProfileOpen(true)} />

      <section>
        <h2 style={{ margin: "0 0 0.75rem", fontSize: "var(--era-text-xl)" }}>Мои результаты</h2>
        {grouped.length === 0 ? (
          <EmptyState text="Пока здесь только автоматически подтверждённые результаты ЭРА. Добавьте образование, достижения, сертификаты или опыт вне организации." />
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
            {grouped.map(([label, items]) => (
              <div key={label}>
                <h3 style={{ margin: "0 0 0.55rem", fontSize: "var(--era-text-md)" }}>{label}</h3>
                <div style={{ display: "flex", flexDirection: "column", gap: "0.7rem" }}>
                  {items.map((item) => (
                    <ItemCard
                      key={item.id}
                      item={item}
                      busy={busyId === item.id}
                      onUpload={(file) => void actOnItem(item.id, () => uploadCareerEvidence(item.id, file), "Подтверждение прикреплено")}
                      onVerify={() => void actOnItem(item.id, () => submitCareerVerification(item.id), "Отправлено на проверку")}
                      onToggleResume={() => void actOnItem(item.id, () => updateCareerItem(item.id, { include_in_resume: !item.include_in_resume }), "Настройка резюме обновлена")}
                      onDelete={() => void actOnItem(item.id, () => deleteCareerItem(item.id), "Запись удалена")}
                    />
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section>
        <h2 style={{ margin: "0 0 0.75rem", fontSize: "var(--era-text-xl)" }}>Документы</h2>
        <button
          type="button"
          className="era-btn-primary"
          disabled={downloading || sendingResume}
          onClick={() => openExportInterview("download")}
          style={{ width: "100%" }}
        >
          {downloading ? "Формируем…" : "Скачать резюме"}
        </button>
        <button
          type="button"
          className="era-btn-secondary"
          disabled={sendingResume || downloading}
          onClick={() => openExportInterview("send")}
          style={{ width: "100%", marginTop: "0.55rem" }}
        >
          {sendingResume ? "Отправляем…" : "Получить в боте"}
        </button>
        <p style={{ margin: "0.55rem 0 0", color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)" }}>
          Перед выгрузкой спросим навыки и коротко о себе. Сертификаты можно приложить в конце PDF.
        </p>

        <Card style={{ marginTop: "0.75rem" }}>
          <strong>Рекомендация ЭРА</strong>
          <p style={{ margin: "0.5rem 0", color: "var(--era-text-muted)" }}>{data.automatic_recommendation.text}</p>
          <p style={{ margin: "0.6rem 0 0", color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)" }}>{data.automatic_recommendation.privacy_note}</p>
          <div style={{ marginTop: "0.8rem", paddingTop: "0.8rem", borderTop: "1px solid var(--era-border)" }}>
            {!data.official_recommendation && (
              <button type="button" disabled={saving} onClick={() => void requestRecommendation()}>Запросить официальное письмо</button>
            )}
            {data.official_recommendation?.status === "requested" && <p style={{ margin: 0 }}>◌ Официальное письмо на утверждении</p>}
            {data.official_recommendation?.status === "rejected" && (
              <div>
                <p style={{ margin: "0 0 0.6rem" }}>Нужно уточнить запрос: {data.official_recommendation.rejection_comment || "без комментария"}</p>
                <button type="button" disabled={saving} onClick={() => void requestRecommendation()}>Отправить новый запрос</button>
              </div>
            )}
            {data.official_recommendation?.status === "approved" && (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                <button type="button" className="era-btn-primary" disabled={sendingRecommendation || downloading} onClick={() => void sendRecommendationToChat()}>
                  {sendingRecommendation ? "Отправляем…" : `Отправить в Telegram · ${data.official_recommendation.document_number}`}
                </button>
                <button type="button" className="era-btn-secondary" disabled={downloading || sendingRecommendation} onClick={() => void downloadRecommendation()}>
                  Скачать официальное письмо · {data.official_recommendation.document_number}
                </button>
              </div>
            )}
          </div>
        </Card>
      </section>

      <BottomSheet open={addOpen} onClose={() => setAddOpen(false)} title="Добавить в портфолио">
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <select value={form.item_type} onChange={(event) => setForm((prev) => ({ ...prev, item_type: event.target.value }))} style={{ minHeight: 44 }}>
            {ITEM_TYPES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
          </select>
          <input placeholder="Название *" value={form.title} onChange={(event) => setForm((prev) => ({ ...prev, title: event.target.value }))} />
          <input placeholder="Организация" value={form.organization ?? ""} onChange={(event) => setForm((prev) => ({ ...prev, organization: event.target.value }))} />
          <textarea placeholder="За что / что именно сделал / какой результат" rows={4} value={form.description ?? ""} onChange={(event) => setForm((prev) => ({ ...prev, description: event.target.value }))} />
          <input type="date" value={form.issued_at ?? ""} onChange={(event) => setForm((prev) => ({ ...prev, issued_at: event.target.value || null }))} />
          <input placeholder="Ссылка на подтверждение или результат" value={form.url ?? ""} onChange={(event) => setForm((prev) => ({ ...prev, url: event.target.value }))} />
          <label style={{ display: "flex", alignItems: "center", gap: "0.55rem" }}><input type="checkbox" checked={form.include_in_resume ?? true} onChange={(event) => setForm((prev) => ({ ...prev, include_in_resume: event.target.checked }))} />Добавлять в резюме</label>
          <button type="button" className="era-btn-primary" disabled={saving} onClick={() => void createItem()}>{saving ? "Сохраняем…" : "Добавить"}</button>
          <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)" }}>После создания можно прикрепить PDF, фото или документ и отправить запись на подтверждение ЭРА.</p>
        </div>
      </BottomSheet>

      <BottomSheet open={profileOpen} onClose={() => setProfileOpen(false)} title="Профессиональный профиль">
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <input placeholder="Кто ты / профессиональное позиционирование" value={profileDraft.headline} onChange={(event) => setProfileDraft((prev) => ({ ...prev, headline: event.target.value }))} />
          <textarea rows={5} placeholder="О себе — 3–5 сильных предложений" value={profileDraft.about} onChange={(event) => setProfileDraft((prev) => ({ ...prev, about: event.target.value }))} />
          <textarea rows={3} placeholder="Навыки через запятую: коммуникация, организация, дизайн…" value={profileDraft.skills} onChange={(event) => setProfileDraft((prev) => ({ ...prev, skills: event.target.value }))} />
          <textarea rows={4} placeholder={"Языки — по одному на строку\nРусский — C2\nАнглийский — B2"} value={profileDraft.languages} onChange={(event) => setProfileDraft((prev) => ({ ...prev, languages: event.target.value }))} />
          <button type="button" className="era-btn-primary" disabled={saving} onClick={() => void saveProfile()}>{saving ? "Сохраняем…" : "Сохранить"}</button>
        </div>
      </BottomSheet>

      <BottomSheet open={exportOpen} onClose={() => setExportOpen(false)} title="Перед выгрузкой резюме">
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <p style={{ margin: 0, color: "var(--era-text-muted)", fontSize: "var(--era-text-sm)" }}>
            Ответьте коротко — эти формулировки попадут в PDF вместе с подтверждёнными участиями и сертификатами ЭРА.
          </p>
          <input
            placeholder="Как вас представить? (позиция / роль)"
            value={exportDraft.headline}
            onChange={(event) => setExportDraft((prev) => ({ ...prev, headline: event.target.value }))}
          />
          <textarea
            rows={4}
            placeholder="О себе — 3–5 сильных предложений"
            value={exportDraft.about}
            onChange={(event) => setExportDraft((prev) => ({ ...prev, about: event.target.value }))}
          />
          <textarea
            rows={3}
            placeholder="Ключевые навыки через запятую"
            value={exportDraft.skills}
            onChange={(event) => setExportDraft((prev) => ({ ...prev, skills: event.target.value }))}
          />
          <textarea
            rows={3}
            placeholder={"Языки — по одному на строку\nРусский — C2"}
            value={exportDraft.languages}
            onChange={(event) => setExportDraft((prev) => ({ ...prev, languages: event.target.value }))}
          />
          <div style={{ display: "grid", gap: "0.4rem" }}>
            <strong style={{ fontSize: "0.85rem" }}>Формат PDF</strong>
            {(
              [
                { value: "resume", label: "Резюме 1–2 стр." },
                { value: "portfolio", label: "Полное портфолио" },
              ] as const
            ).map((option) => (
              <label key={option.value} style={{ display: "flex", gap: "0.5rem", alignItems: "center", fontSize: "0.86rem" }}>
                <input
                  type="radio"
                  name="resume-mode"
                  checked={resumeMode === option.value}
                  onChange={() => setResumeMode(option.value)}
                />
                {option.label}
              </label>
            ))}
          </div>
          <fieldset aria-label="Приложить сертификаты" style={{ display: "grid", gap: "0.45rem", border: "1px solid var(--era-border)", borderRadius: "var(--era-radius-md, 12px)", padding: "0.7rem", margin: 0, minWidth: 0 }}>
            <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", fontWeight: 700 }}>
              <input
                type="checkbox"
                role="switch"
                checked={attachOn}
                disabled={attachmentsLoading || !attachments || attachments.selected_count === 0}
                onChange={(event) => setAttachOn(event.target.checked)}
              />
              {`Приложить сертификаты${attachments ? ` (${attachments.selected_count})` : ""}`}
            </label>
            {attachmentsError && (
              <button type="button" onClick={() => void loadAttachments(true)}>Не удалось загрузить список. Повторить</button>
            )}
            {attachments && attachments.items.length === 0 && (
              <span style={{ color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)" }}>
                Пока нет сертификатов и загруженных документов.
              </span>
            )}
            {attachments?.items.map((doc) => {
              const locked = doc.reason === "revoked" || doc.reason === "rejected" || doc.reason === "unsupported_format";
              return (
                <label key={doc.key} style={{ display: "flex", gap: "0.5rem", alignItems: "flex-start", fontSize: "0.82rem", minWidth: 0 }}>
                  <input
                    type="checkbox"
                    checked={doc.selected}
                    disabled={locked || doc.item_id === null}
                    onChange={(event) => doc.item_id !== null && void toggleAttachmentVisibility(doc.item_id, event.target.checked)}
                  />
                  <span style={{ minWidth: 0, overflowWrap: "anywhere" }}>
                    {doc.title}
                    {doc.number ? ` · ${doc.number}` : ""}
                    {doc.kind === "document" && !doc.verified ? " · загружено вами, ЭРА не проверяла" : ""}
                    {doc.reason ? ` · ${ATTACHMENT_REASON_LABEL[doc.reason] ?? doc.reason}` : ""}
                  </span>
                </label>
              );
            })}
            <span style={{ color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)" }}>
              Страницы сертификатов добавятся в конец PDF. Скрытые и отозванные документы не попадают в файл.
            </span>
          </fieldset>
          {attachFailures.length > 0 && (
            <div role="alert" style={{ display: "grid", gap: "0.45rem", border: "1px solid var(--era-danger, #e32731)", borderRadius: "var(--era-radius-md, 12px)", padding: "0.7rem" }}>
              <strong>Не удалось приложить документ</strong>
              <ul style={{ margin: 0, paddingLeft: "1.1rem" }}>
                {attachFailures.map((failure) => (
                  <li key={failure.key} style={{ overflowWrap: "anywhere" }}>
                    {failure.title}{failure.number ? ` · ${failure.number}` : ""}
                  </li>
                ))}
              </ul>
              <span style={{ color: "var(--era-text-muted)", fontSize: "var(--era-text-xs)" }}>
                PDF не создан, чтобы вы не получили файл без нужных страниц.
              </span>
              <button type="button" className="era-btn-primary" disabled={downloading || sendingResume || attachmentsLoading} onClick={() => void confirmExportInterview()}>
                Повторить
              </button>
              <button
                type="button"
                className="era-btn-secondary"
                disabled={downloading || sendingResume || attachmentsLoading}
                onClick={() => void confirmExportInterview(attachFailures.map((failure) => failure.key))}
              >
                {exportMode === "send" ? "Отправить без него" : "Скачать без него"}
              </button>
            </div>
          )}
          <button
            type="button"
            className="era-btn-primary"
            disabled={downloading || sendingResume || attachmentsLoading}
            onClick={() => void confirmExportInterview()}
          >
            {attachmentsLoading
              ? "Загружаем документы…"
              : exportMode === "send"
              ? (sendingResume ? "Отправляем…" : "Сохранить и отправить PDF")
              : (downloading ? "Формируем…" : "Сохранить и скачать PDF")}
          </button>
        </div>
      </BottomSheet>
    </div>
  );
}
