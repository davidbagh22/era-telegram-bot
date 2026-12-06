import { useCallback, useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import {
  describeActionError,
  fetchBroadcastAudienceOptions,
  fetchBroadcastPreviewCount,
  sendChatBroadcast,
  sendPersonalBroadcast,
} from "../../../api/client";
import { fetchBroadcastDraft, saveBroadcastDraft } from "../../../api/adminEnriched";
import { BottomSheet } from "../../../components/BottomSheet";
import { Card } from "../../../components/Card";
import { StatusBadge } from "../../../components/StatusBadge";
import { useAsync } from "../../../hooks/useAsync";
import type { BroadcastAudience, ChatBroadcastKey } from "../../../types/admin";

const inputStyle = {
  width: "100%",
  fontFamily: "var(--era-font-body)",
  padding: "0.5rem",
  borderRadius: "0.5rem",
  border: "1px solid var(--era-border)",
  background: "var(--era-bg)",
  color: "var(--era-text)",
} as const;

const pickerButtonStyle = {
  width: "100%",
  textAlign: "left",
  fontFamily: "var(--era-font-body)",
  minHeight: "2.75rem",
  padding: "0.625rem 0.75rem",
  borderRadius: "0.75rem",
  border: "1px solid var(--era-border)",
  background: "var(--era-surface)",
  color: "var(--era-text)",
} satisfies CSSProperties;

const optionRowStyle = {
  display: "flex",
  alignItems: "center",
  gap: "0.5rem",
  width: "100%",
  textAlign: "left",
  fontFamily: "var(--era-font-body)",
  fontSize: "0.9375rem",
  padding: "0.625rem 0.25rem",
  border: "none",
  borderBottom: "1px solid var(--era-border)",
  background: "transparent",
  color: "var(--era-text)",
} satisfies CSSProperties;

const AUDIENCE_LABELS: Record<BroadcastAudience, string> = {
  all: "Все участники",
  role: "По роли",
  department: "По департаменту",
  direction: "По направлению",
  age: "По возрасту",
  city: "По городу",
};

const CHAT_LABELS: Record<ChatBroadcastKey, string> = {
  general: "Общий чат",
  internal: "Внутренние связи",
  external: "Внешние связи",
  leaders: "Чат лидеров",
};

type DestinationKind = "personal" | "chat";

/** One compose form: text + кому/куда + «Проверить и отправить». */
export function BroadcastPanel({ persistDraft = false }: { persistDraft?: boolean } = {}) {
  const options = useAsync(() => fetchBroadcastAudienceOptions(), []);

  const [kind, setKind] = useState<DestinationKind>("personal");
  const [audience, setAudience] = useState<BroadcastAudience>("all");
  const [filterValue, setFilterValue] = useState("");
  const [chatKey, setChatKey] = useState<ChatBroadcastKey>("general");
  const [text, setText] = useState("");
  const [showAudienceSheet, setShowAudienceSheet] = useState(false);
  const [showChatSheet, setShowChatSheet] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [sending, setSending] = useState(false);
  const [personalResult, setPersonalResult] = useState<{
    total: number;
    sent: number;
    failed: number;
    duplicates: number;
  } | null>(null);
  const [chatResult, setChatResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [recipientCount, setRecipientCount] = useState<number | null>(null);
  const [countLoading, setCountLoading] = useState(false);
  const [draftReady, setDraftReady] = useState(!persistDraft);

  useEffect(() => {
    if (!persistDraft) return;
    let cancelled = false;
    fetchBroadcastDraft()
      .then(({ draft }) => {
        if (cancelled || !draft) return;
        if (draft.mode === "chat") {
          setKind("chat");
          setChatKey((draft.chat_key as ChatBroadcastKey) || "general");
          setText(draft.text || "");
        } else {
          setKind("personal");
          setAudience((draft.audience as BroadcastAudience) || "all");
          setFilterValue(draft.filter_value || "");
          setText(draft.text || "");
        }
      })
      .catch(() => undefined)
      .finally(() => {
        if (!cancelled) setDraftReady(true);
      });
    return () => {
      cancelled = true;
    };
  }, [persistDraft]);

  useEffect(() => {
    if (!persistDraft || !draftReady) return;
    const timer = window.setTimeout(() => {
      void saveBroadcastDraft({
        mode: kind === "chat" ? "chat" : "personal",
        audience,
        filter_value: filterValue,
        chat_key: chatKey,
        text,
        event_id: null,
        scheduled_at: null,
      }).catch(() => undefined);
    }, 800);
    return () => window.clearTimeout(timer);
  }, [persistDraft, draftReady, kind, audience, filterValue, chatKey, text]);

  const needsFilter = kind === "personal" && audience !== "all";
  const filterOptions =
    audience === "role" ? options.status === "ready" ? options.data.roles : []
    : audience === "department" ? options.status === "ready" ? options.data.departments : []
    : audience === "direction" ? options.status === "ready" ? options.data.directions : []
    : audience === "age" ? options.status === "ready" ? options.data.ages : []
    : [];

  useEffect(() => {
    if (kind !== "personal") {
      setRecipientCount(null);
      return;
    }
    if (needsFilter && !filterValue) {
      setRecipientCount(null);
      return;
    }
    let cancelled = false;
    setCountLoading(true);
    fetchBroadcastPreviewCount(audience, needsFilter ? filterValue : null)
      .then((result) => {
        if (!cancelled) setRecipientCount(result.count);
      })
      .catch(() => {
        if (!cancelled) setRecipientCount(null);
      })
      .finally(() => {
        if (!cancelled) setCountLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [kind, audience, needsFilter, filterValue]);

  const filterValueLabel =
    audience === "city"
      ? filterValue
      : filterOptions.find((option) => option.value === filterValue)?.label ?? filterValue;

  const destinationLabel = kind === "chat"
    ? CHAT_LABELS[chatKey]
    : `${AUDIENCE_LABELS[audience]}${needsFilter && filterValueLabel ? ` · ${filterValueLabel}` : ""}`;

  const canReview = Boolean(text.trim()) && !(needsFilter && !filterValue.trim());

  const personalCampaign = useRef<{ signature: string; key: string } | null>(null);

  const handleSend = useCallback(async () => {
    setSending(true);
    setError(null);
    try {
      if (kind === "chat") {
        await sendChatBroadcast(chatKey, text.trim());
        setChatResult("Сообщение отправлено ✅");
        setPersonalResult(null);
      } else {
        const signature = JSON.stringify([audience, filterValue, text.trim()]);
        if (!personalCampaign.current || personalCampaign.current.signature !== signature) {
          personalCampaign.current = { signature, key: crypto.randomUUID() };
        }
        const result = await sendPersonalBroadcast({
          campaign_key: personalCampaign.current.key,
          audience,
          filter_value: needsFilter ? filterValue || null : null,
          text: text.trim(),
        });
        setPersonalResult(result);
        setChatResult(null);
      }
      setText("");
      setConfirming(false);
    } catch (sendError) {
      setError(describeActionError(sendError));
    } finally {
      setSending(false);
    }
  }, [kind, chatKey, text, audience, filterValue, needsFilter]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      <Card>
        <strong>Рассылка</strong>
        <p style={{ margin: "0.25rem 0 0.5rem", color: "var(--era-text-muted)", fontSize: "0.8125rem" }}>
          Текст, кому или куда отправить, затем один шаг проверки.
        </p>
        {error && (
          <p style={{ color: "var(--era-error)", fontSize: "0.8125rem", margin: "0 0 0.5rem" }}>{error}</p>
        )}
        {personalResult && (
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.375rem", margin: "0 0 0.5rem" }}>
            <StatusBadge label={`Получателей: ${personalResult.total}`} />
            <StatusBadge label={`Доставлено: ${personalResult.sent}`} tone="violet" />
            {personalResult.failed > 0 && (
              <StatusBadge label={`Ошибок: ${personalResult.failed}`} tone="red" />
            )}
            {personalResult.duplicates > 0 && (
              <StatusBadge label={`Дублей: ${personalResult.duplicates}`} />
            )}
          </div>
        )}
        {chatResult && (
          <p style={{ color: "var(--era-text-muted)", fontSize: "0.8125rem", margin: "0 0 0.5rem" }}>{chatResult}</p>
        )}

        {!confirming ? (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem" }}>
              <button
                type="button"
                className={kind === "personal" ? "era-btn-primary" : undefined}
                aria-pressed={kind === "personal"}
                onClick={() => setKind("personal")}
                style={{ minHeight: "2.5rem" }}
              >
                Личные сообщения
              </button>
              <button
                type="button"
                className={kind === "chat" ? "era-btn-primary" : undefined}
                aria-pressed={kind === "chat"}
                onClick={() => setKind("chat")}
                style={{ minHeight: "2.5rem" }}
              >
                В чат
              </button>
            </div>

            {kind === "personal" ? (
              <>
                <button type="button" style={pickerButtonStyle} onClick={() => setShowAudienceSheet(true)}>
                  Кому: {destinationLabel}
                </button>
                <p style={{ margin: 0, fontSize: "0.8125rem", color: "var(--era-text-muted)" }}>
                  {countLoading
                    ? "Считаем получателей…"
                    : recipientCount !== null
                      ? `Получателей: ${recipientCount}`
                      : needsFilter
                        ? "Выберите значение фильтра, чтобы увидеть число получателей."
                        : ""}
                </p>
              </>
            ) : (
              <button type="button" style={pickerButtonStyle} onClick={() => setShowChatSheet(true)}>
                Куда: {CHAT_LABELS[chatKey]}
              </button>
            )}

            <label style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
              <strong>Текст</strong>
              <textarea
                placeholder="Текст рассылки"
                value={text}
                onChange={(e) => setText(e.target.value)}
                rows={5}
                style={inputStyle}
              />
            </label>
            <button
              type="button"
              className="era-btn-primary"
              disabled={!canReview}
              onClick={() => setConfirming(true)}
            >
              Проверить и отправить
            </button>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
              <strong>{destinationLabel}</strong>
              {kind === "personal" && recipientCount !== null && (
                <StatusBadge label={`Получателей: ${recipientCount}`} tone="violet" />
              )}
            </div>
            <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{text}</p>
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <button type="button" className="era-btn-primary" disabled={sending} onClick={() => void handleSend()}>
                {sending ? "Отправляем…" : "Подтвердить отправку"}
              </button>
              <button type="button" disabled={sending} onClick={() => setConfirming(false)}>
                Назад
              </button>
            </div>
          </div>
        )}
      </Card>

      <BottomSheet open={showAudienceSheet} onClose={() => setShowAudienceSheet(false)} title="Кому отправить">
        <div style={{ display: "flex", flexDirection: "column" }}>
          {Object.entries(AUDIENCE_LABELS).map(([value, label]) => (
            <button
              key={value}
              type="button"
              style={optionRowStyle}
              onClick={() => {
                setAudience(value as BroadcastAudience);
                setFilterValue("");
              }}
            >
              <input type="radio" readOnly checked={audience === value} />
              {label}
            </button>
          ))}
          {needsFilter && (
            <div style={{ marginTop: "0.75rem" }}>
              {audience === "city" ? (
                <input
                  placeholder="Город так, как он указан в анкетах"
                  value={filterValue}
                  onChange={(e) => setFilterValue(e.target.value)}
                  style={inputStyle}
                />
              ) : (
                <select value={filterValue} onChange={(e) => setFilterValue(e.target.value)} style={inputStyle}>
                  <option value="">Выберите значение</option>
                  {filterOptions.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              )}
            </div>
          )}
          <button
            type="button"
            className="era-btn-primary"
            style={{ marginTop: "0.75rem" }}
            onClick={() => setShowAudienceSheet(false)}
          >
            Готово
          </button>
        </div>
      </BottomSheet>

      <BottomSheet open={showChatSheet} onClose={() => setShowChatSheet(false)} title="Куда отправить">
        <div style={{ display: "flex", flexDirection: "column" }}>
          {Object.entries(CHAT_LABELS).map(([value, label]) => (
            <button
              key={value}
              type="button"
              style={optionRowStyle}
              onClick={() => {
                setChatKey(value as ChatBroadcastKey);
                setShowChatSheet(false);
              }}
            >
              <input type="radio" readOnly checked={chatKey === value} />
              {label}
            </button>
          ))}
        </div>
      </BottomSheet>
    </div>
  );
}
