import { useEffect, useState } from "react";
import {
  fetchMiniAppEditorState,
  publishMiniAppEditorDraft,
  saveMiniAppEditorDraft,
  type EditableBlock,
  type EditableScreen,
} from "../../api/adminEnriched";
import { describeActionError } from "../../api/client";
import { ActionCell } from "../../components/ActionCell";
import { Card } from "../../components/Card";
import { EmptyState } from "../../components/EmptyState";
import { useAsync } from "../../hooks/useAsync";

export function AdminMiniAppEditorScreen({
  onBack,
  onOpenEntity,
}: {
  onBack: () => void;
  onOpenEntity: (entity: "events" | "tasks" | "projects" | "points" | "certificates") => void;
}) {
  const [refreshKey, setRefreshKey] = useState(0);
  const state = useAsync(() => fetchMiniAppEditorState(), [refreshKey]);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [blocks, setBlocks] = useState<EditableBlock[]>([]);
  const [previewMode, setPreviewMode] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const screens: EditableScreen[] = state.status === "ready" ? state.data.draft : [];
  const selectedScreen = screens.find((s) => s.key === selectedKey) ?? null;

  useEffect(() => {
    if (selectedScreen) {
      setBlocks(selectedScreen.blocks.map((b) => ({ ...b })));
    }
  }, [selectedKey, state.status]);

  const moveBlock = (index: number, delta: number) => {
    const next = [...blocks];
    const target = index + delta;
    if (target < 0 || target >= next.length) return;
    [next[index], next[target]] = [next[target], next[index]];
    setBlocks(next.map((b, i) => ({ ...b, order: i + 1 })));
  };

  const updateBlock = (index: number, patch: Partial<EditableBlock>) => {
    setBlocks((prev) => prev.map((b, i) => (i === index ? { ...b, ...patch } : b)));
  };

  const saveDraft = async () => {
    if (!selectedScreen) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await saveMiniAppEditorDraft(selectedScreen.key, blocks);
      setNotice("Черновик сохранён. Проверьте предпросмотр и нажмите «Опубликовать».");
      setRefreshKey((k) => k + 1);
    } catch (e) {
      setError(describeActionError(e));
    } finally {
      setBusy(false);
    }
  };

  const publish = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await publishMiniAppEditorDraft();
      setNotice("Изменения опубликованы для участников.");
      setRefreshKey((k) => k + 1);
    } catch (e) {
      setError(describeActionError(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem", minWidth: 0 }}>
      <button type="button" onClick={selectedScreen ? () => setSelectedKey(null) : onBack} style={{ alignSelf: "flex-start" }}>
        {selectedScreen ? "← К экранам" : "← Главная"}
      </button>
      <div>
        <h1 style={{ margin: 0, fontSize: "var(--era-text-2xl)" }}>
          {selectedScreen ? selectedScreen.title : "Редактировать Мини-апп"}
        </h1>
        <p style={{ margin: "0.35rem 0 0", color: "var(--era-text-muted)" }}>
          {selectedScreen
            ? "Просмотр глазами участника и правка блоков с предпросмотром и публикацией."
            : "Выберите экран участника для просмотра и редактирования."}
        </p>
      </div>

      {error && <p role="alert" style={{ color: "var(--era-error)", margin: 0 }}>{error}</p>}
      {notice && <p role="status" style={{ color: "var(--era-text-muted)", margin: 0 }}>{notice}</p>}

      {state.status === "loading" && <EmptyState text="Загружаем конфигурацию экранов…" />}
      {state.status === "error" && <EmptyState text="Не удалось загрузить редактор Мини-апп." />}

      {state.status === "ready" && !selectedScreen && (
        <>
          {state.data.has_unpublished_changes && (
            <Card>
              <strong>Есть неопубликованный черновик</strong>
              <div style={{ marginTop: "0.5rem" }}>
                <button type="button" className="era-btn-primary" disabled={busy} onClick={() => void publish()}>
                  {busy ? "Публикуем…" : "Опубликовать изменения"}
                </button>
              </div>
            </Card>
          )}
          <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
            {screens.map((screen) => (
              <ActionCell
                key={screen.key}
                title={screen.title}
                description={`Блоков: ${screen.blocks.length} · Видимых: ${screen.blocks.filter((b) => b.visible).length}`}
                onClick={() => setSelectedKey(screen.key)}
              />
            ))}
          </div>
          {state.data.history.length > 0 && (
            <details>
              <summary>История правок ({state.data.history.length})</summary>
              <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem", marginTop: "0.5rem" }}>
                {state.data.history.slice(0, 10).map((h) => (
                  <p key={h.id} style={{ margin: 0, fontSize: "0.82rem", color: "var(--era-text-muted)" }}>
                    {h.at ? new Date(h.at).toLocaleString("ru-RU") : ""} · {h.action}
                  </p>
                ))}
              </div>
            </details>
          )}
        </>
      )}

      {selectedScreen && (
        <>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <button type="button" aria-pressed={previewMode} onClick={() => setPreviewMode((v) => !v)}>
              {previewMode ? "Скрыть предпросмотр" : "Показать глазами участника"}
            </button>
            <button
              type="button"
              onClick={() =>
                onOpenEntity(
                  selectedScreen.entity_action === "events"
                    ? "events"
                    : selectedScreen.entity_action === "tasks"
                      ? "tasks"
                      : selectedScreen.entity_action === "projects"
                        ? "projects"
                        : selectedScreen.entity_action === "certificates"
                          ? "certificates"
                          : "points",
                )
              }
            >
              Открыть исходные записи →
            </button>
          </div>

          {previewMode && (
            <Card style={{ borderStyle: "dashed" }}>
              <p style={{ margin: "0 0 0.5rem", fontSize: "0.75rem", color: "var(--era-text-muted)", textTransform: "uppercase" }}>
                Предпросмотр глазами участника
              </p>
              <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
                {blocks.filter((b) => b.visible).map((b) => (
                  <Card key={b.id}>
                    <strong>{b.title || "Без заголовка"}</strong>
                    {b.subtitle && <p style={{ margin: "0.25rem 0 0", color: "var(--era-text-muted)", fontSize: "0.85rem" }}>{b.subtitle}</p>}
                    {b.body && <p style={{ margin: "0.35rem 0 0", fontSize: "0.85rem" }}>{b.body}</p>}
                    {b.cta_label && (
                      <div style={{ marginTop: "0.5rem" }}>
                        <span style={{ display: "inline-block", padding: "0.3rem 0.7rem", borderRadius: 999, background: "var(--era-surface-2)", fontSize: "0.8rem" }}>
                          {b.cta_label}
                        </span>
                      </div>
                    )}
                  </Card>
                ))}
                {blocks.filter((b) => b.visible).length === 0 && (
                  <p style={{ margin: 0, color: "var(--era-text-muted)" }}>Все блоки скрыты.</p>
                )}
              </div>
            </Card>
          )}

          {blocks.map((block, index) => (
            <Card key={block.id} style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
                <strong>Блок #{index + 1} ({block.id})</strong>
                <div style={{ display: "flex", gap: "0.35rem" }}>
                  <button type="button" disabled={index === 0} onClick={() => moveBlock(index, -1)}>↑</button>
                  <button type="button" disabled={index === blocks.length - 1} onClick={() => moveBlock(index, 1)}>↓</button>
                </div>
              </div>
              <label style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
                <input
                  type="checkbox"
                  checked={block.visible}
                  onChange={(e) => updateBlock(index, { visible: e.target.checked })}
                />
                Показывать блок участникам
              </label>
              <label>
                Заголовок
                <input style={{ width: "100%", boxSizing: "border-box" }} value={block.title} onChange={(e) => updateBlock(index, { title: e.target.value })} />
              </label>
              <label>
                Подзаголовок
                <input style={{ width: "100%", boxSizing: "border-box" }} value={block.subtitle} onChange={(e) => updateBlock(index, { subtitle: e.target.value })} />
              </label>
              <label>
                Текст
                <textarea style={{ width: "100%", boxSizing: "border-box" }} rows={2} value={block.body} onChange={(e) => updateBlock(index, { body: e.target.value })} />
              </label>
              <label>
                Текст кнопки
                <input style={{ width: "100%", boxSizing: "border-box" }} value={block.cta_label} onChange={(e) => updateBlock(index, { cta_label: e.target.value })} />
              </label>
              <label>
                Ссылка кнопки (#/... или https://...)
                <input style={{ width: "100%", boxSizing: "border-box" }} value={block.cta_link} onChange={(e) => updateBlock(index, { cta_link: e.target.value })} />
              </label>
              <label>
                URL изображения (опционально)
                <input style={{ width: "100%", boxSizing: "border-box" }} value={block.image_url} onChange={(e) => updateBlock(index, { image_url: e.target.value })} />
              </label>
            </Card>
          ))}

          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <button type="button" disabled={busy} onClick={() => void saveDraft()}>
              {busy ? "Сохраняем…" : "Сохранить черновик"}
            </button>
            <button type="button" className="era-btn-primary" disabled={busy} onClick={() => void publish()}>
              {busy ? "Публикуем…" : "Опубликовать"}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
