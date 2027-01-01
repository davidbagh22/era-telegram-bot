import { useState } from "react";
import { fetchHome, fetchOpportunities } from "../../api/client";
import { downloadCertificate, fetchCertificates } from "../../api/career";
import { Card } from "../../components/Card";
import { useAsync } from "../../hooks/useAsync";

/** Clear thresholds for branded certificates / thank-you letters (owner policy 17.11.2026). */
const LADDER = [
  { issuer: "ЭРА", points: 2000, label: "Сертификат ЭРА", catalogTitle: "Сертификат участника ЭРА" },
  { issuer: "Дом Москвы", points: 5000, label: "Сертификат Дома Москвы", catalogTitle: "Сертификат Дома Москвы" },
  { issuer: "Русский дом", points: 5000, label: "Сертификат Русского дома", catalogTitle: "Сертификат Русского дома" },
  { issuer: "КСООРС", points: 5000, label: "Сертификат КСООРС", catalogTitle: "Сертификат КСООРС" },
  { issuer: "АСРВВА", points: 5000, label: "Сертификат АСРВВА", catalogTitle: "Сертификат АСРВВА" },
] as const;

/** Ladder short names → recognition catalog partner.name values. */
const ISSUER_ALIASES: Record<(typeof LADDER)[number]["issuer"], string> = {
  "ЭРА": "ЭРА",
  "Дом Москвы": "Дом Москвы в Ереване",
  "Русский дом": "Русский дом",
  "КСООРС": "КСООРС Армении",
  "АСРВВА": "Ассоциация студентов российских вузов в Армении",
};

type LadderItem = (typeof LADDER)[number];

async function openCertificateApplication(item: LadderItem): Promise<void> {
  const offers = await fetchOpportunities({
    scope: "all",
    state: "available",
    issuer: ISSUER_ALIASES[item.issuer],
    type: "certificate",
    sort: "by_organization",
  });
  const match =
    offers.find((offer) => offer.title === item.catalogTitle)
    ?? offers.find((offer) => offer.required_points === item.points && offer.eligible)
    ?? offers.find((offer) => offer.eligible)
    ?? offers[0];
  if (match) {
    window.location.hash = `#/opportunities/${match.id}`;
    return;
  }
  document.getElementById("opportunities-offers")?.scrollIntoView({ block: "start", behavior: "smooth" });
}

export function CertificatesPanel() {
  const home = useAsync(() => fetchHome(), []);
  const pointsBalance = home.status === "ready" ? home.data.points_balance : 0;
  const [pendingLabel, setPendingLabel] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const handleApply = async (item: LadderItem) => {
    setPendingLabel(item.label);
    setActionError(null);
    try {
      await openCertificateApplication(item);
    } catch {
      setActionError("Не удалось открыть заявление. Попробуйте ещё раз.");
    } finally {
      setPendingLabel(null);
    }
  };

  return (
    <section aria-label="Сертификаты и благодарственные письма" style={{ display: "grid", gap: "0.65rem" }}>
      <div>
        <p style={{ margin: 0, fontSize: "0.72rem", fontWeight: 850, letterSpacing: "0.06em", color: "var(--era-text-muted)", textTransform: "uppercase" }}>
          Документы
        </p>
        <h2 style={{ margin: "0.25rem 0 0", fontSize: "var(--era-text-xl)" }}>Сертификаты и благодарности</h2>
        <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-muted)", fontSize: "0.84rem", lineHeight: 1.45 }}>
          Баллы копятся в профиле и открывают заявление. Сейчас у вас{" "}
          {home.status === "ready" ? pointsBalance.toLocaleString("ru-RU") : "…"} баллов.
        </p>
      </div>
      {actionError && <p style={{ margin: 0, color: "var(--era-error)", fontSize: "0.82rem" }}>{actionError}</p>}
      <div style={{ display: "grid", gap: "0.45rem" }}>
        {LADDER.map((item) => {
          const ready = pointsBalance >= item.points;
          const pending = pendingLabel === item.label;
          return (
            <Card key={item.label} style={{ padding: "0.85rem" }}>
              <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: "0.75rem", alignItems: "flex-start" }}>
                <div style={{ flex: "1 1 10rem", minWidth: 0 }}>
                  <strong style={{ display: "block" }}>{item.label}</strong>
                  <span style={{ display: "block", marginTop: 3, color: "var(--era-text-muted)", fontSize: "0.78rem" }}>
                    {item.issuer} · порог {item.points.toLocaleString("ru-RU")} баллов
                  </span>
                </div>
                <button
                  type="button"
                  className={ready ? "era-btn-primary" : undefined}
                  disabled={!ready || home.status !== "ready" || pendingLabel !== null}
                  onClick={() => { void handleApply(item); }}
                  style={{ flexShrink: 0, minHeight: "2.5rem", opacity: ready ? 1 : 0.55 }}
                >
                  {!ready ? "Ещё рано" : pending ? "Открываем…" : "Подать заявление"}
                </button>
              </div>
            </Card>
          );
        })}
      </div>
    </section>
  );
}

/** Owner decision 2026-12: points unlock exactly one certificate, issued
 * automatically at 1000 points. No application, no partner ladder. */
export const PARTICIPANT_CERTIFICATE_POINTS = 1000;

export function ParticipantCertificatePanel() {
  const home = useAsync(() => fetchHome(), []);
  const certificates = useAsync(() => fetchCertificates(), []);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const balance = home.status === "ready" ? home.data.points_balance : 0;
  const issued = certificates.status === "ready"
    ? certificates.data.find((item) => item.kind === "points" && item.status === "issued") ?? null
    : null;
  const progress = Math.min(100, Math.round((balance / PARTICIPANT_CERTIFICATE_POINTS) * 100));

  const download = async (id: number, number: string) => {
    setDownloadError(null);
    try {
      const blob = await downloadCertificate(id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${number}.pdf`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      setDownloadError("Не удалось скачать. Сертификат также пришёл в бот.");
    }
  };

  return (
    <section aria-label="Сертификат «Участник ЭРА»" style={{ display: "grid", gap: "0.65rem" }}>
      <Card style={{ padding: "1rem" }}>
        <p style={{ margin: 0, fontSize: "0.72rem", fontWeight: 850, letterSpacing: "0.06em", color: "var(--era-text-muted)", textTransform: "uppercase" }}>
          Сертификат
        </p>
        <h2 style={{ margin: "0.25rem 0 0", fontSize: "var(--era-text-xl)" }}>«Участник ЭРА»</h2>
        {issued ? (
          <>
            <p style={{ margin: "0.4rem 0 0.75rem", color: "var(--era-text-muted)", fontSize: "0.86rem", lineHeight: 1.45 }}>
              Выдан автоматически, № {issued.number}. Он также пришёл вам в бот.
            </p>
            <button type="button" className="era-btn-primary" onClick={() => { void download(issued.id, issued.number); }}>
              Скачать PDF
            </button>
          </>
        ) : (
          <>
            <p style={{ margin: "0.4rem 0 0.6rem", color: "var(--era-text-muted)", fontSize: "0.86rem", lineHeight: 1.45 }}>
              Наберите {PARTICIPANT_CERTIFICATE_POINTS.toLocaleString("ru-RU")} баллов, и сертификат придёт сам. Сейчас{" "}
              {home.status === "ready" ? balance.toLocaleString("ru-RU") : "…"} из {PARTICIPANT_CERTIFICATE_POINTS.toLocaleString("ru-RU")}.
            </p>
            <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress} aria-label="Прогресс до сертификата"
              style={{ height: 8, borderRadius: 999, background: "var(--era-surface-2)", overflow: "hidden" }}>
              <div style={{ width: `${progress}%`, height: "100%", background: "var(--era-primary)" }} />
            </div>
          </>
        )}
        {downloadError && <p style={{ margin: "0.5rem 0 0", color: "var(--era-error)", fontSize: "0.82rem" }}>{downloadError}</p>}
      </Card>
    </section>
  );
}
