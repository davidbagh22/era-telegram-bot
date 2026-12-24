import { useCallback, useState } from "react";
import { describeActionError, fetchDepartmentStructure, updateDepartmentDescription } from "../../../api/client";
import { Card } from "../../../components/Card";
import { EmptyState } from "../../../components/EmptyState";
import { useAsync } from "../../../hooks/useAsync";
import type { DepartmentStructureItem } from "../../../types/admin";
import "../../goals2027.css";

function Editor({ item, onSaved }: { item: DepartmentStructureItem; onSaved: () => void }) {
  const [text, setText] = useState(item.description ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return <details>
    <summary>Изменить описание</summary>
    <form onSubmit={async e => {
      e.preventDefault();
      setBusy(true);
      setError("");
      try { await updateDepartmentDescription(item.id!, text); onSaved(); }
      catch (err) { setError(describeActionError(err)); }
      finally { setBusy(false); }
    }}>
      <label>Описание, которое видит участник<textarea value={text} rows={3} onChange={e => setText(e.target.value)} /></label>
      <button type="submit" disabled={busy || text === (item.description ?? "")}>Сохранить</button>
      {error && <p role="alert">{error}</p>}
    </form>
  </details>;
}

// Mini App equivalent of the bot's "🏛 Редактор структуры" flow
// (app/handlers/admin/management_ready.py) — see app/services/admin_structure_service.py.
export function StructurePanel() {
  const [refreshKey, setRefreshKey] = useState(0);
  const state = useAsync(() => fetchDepartmentStructure(), [refreshKey]);
  const refresh = useCallback(() => setRefreshKey(key => key + 1), []);
  if (state.status === "loading") return <p style={{ color: "var(--era-text-muted)" }}>Загрузка…</p>;
  if (state.status === "error") return <EmptyState text="Не удалось загрузить структуру." />;
  const now = state.data.filter(d => d.current);
  const old = state.data.filter(d => !d.current);
  const departments = now.slice(0, 3);
  return <div className="h1era-stack">
    {departments.map(d => <Card key={d.name} className="h1era">
      <h3>{d.name}</h3>
      {d.description && <p>{d.description}</p>}
      <div className="h1era-pair"><span>Руководитель</span><b>{d.lead ?? "Ждёт назначения"}</b></div>
      <div className="h1era-pair"><span>Заместитель</span><b>{d.deputy ?? "Ждёт назначения"}</b></div>
      {d.id !== null && <Editor key={d.description} item={d} onSaved={refresh} />}
    </Card>)}
    <Card className="h1era">
      <h3>Отдельные должности</h3>
      {now.slice(3).map(d => <div key={d.name} className="h1era-pair"><span>{d.name}</span><b>{d.lead ?? "Ждёт назначения"}</b></div>)}
    </Card>
    {old.length > 0 && <Card className="h1era">
      <details><summary>Прежние департаменты <b>{old.length}</b></summary>
        <p>Здесь остались участники и история прошлых лет.</p>
        {old.map(d => <div key={d.name} className="h1era-goal"><b>{d.name}</b>{d.description && <p>{d.description}</p>}
          <Editor key={d.description} item={d} onSaved={refresh} /></div>)}
      </details>
    </Card>}
  </div>;
}
