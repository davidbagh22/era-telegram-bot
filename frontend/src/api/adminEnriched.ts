import { ApiError, authenticate } from "./client";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";
let cachedToken: string | null = null;

function devTelegramId(): number | undefined {
  const raw = new URLSearchParams(window.location.search).get("devTelegramId");
  if (!raw) return undefined;
  const parsed = Number(raw);
  return Number.isFinite(parsed) ? parsed : undefined;
}

async function getToken(): Promise<string> {
  if (!cachedToken) {
    const initData = window.Telegram?.WebApp?.initData ?? "";
    const auth = await authenticate(initData, devTelegramId());
    cachedToken = auth.token;
  }
  return cachedToken;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await getToken();
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = (await response.json()) as { detail?: string };
      detail = body.detail ?? detail;
    } catch {
      // keep status text
    }
    if (response.status === 401) cachedToken = null;
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

export async function downloadEventParticipantsExcel(eventId: number): Promise<Blob> {
  const token = await getToken();
  const response = await fetch(`${API_BASE_URL}/api/v1/admin/events/${eventId}/participants/export.xlsx`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) {
    if (response.status === 401) cachedToken = null;
    throw new ApiError(response.status, response.statusText);
  }
  return response.blob();
}

export type EnrichedPeriodKind = "7d" | "30d" | "custom";
export type EnrichedBlockKey = "community" | "events" | "tasks_leaders" | "broadcasts";

export interface RatioMetric {
  numerator: number;
  denominator: number;
  percent: number | null;
  status: "ok" | "no_data" | "incomplete_period";
}

export interface AnalyticsBlocksResponse {
  period: {
    kind: EnrichedPeriodKind;
    start_date: string;
    end_date: string;
    timezone: string;
    incomplete_period: boolean;
  };
  community: {
    definition: string;
    confirmed_joins: number;
    confirmed_joins_prev: number;
    bot_starts: number;
    bot_starts_prev: number;
    active_users: number;
    active_users_prev: number;
    first_time_active: number;
    repeat_active: number;
    newcomers_first_task_14d: RatioMetric;
    daily_joins: { date: string; value: number }[];
  };
  events: {
    registrations: number;
    registrations_prev: number;
    cancellations: number;
    confirmed_attendances: number;
    attendance_rate: RatioMetric;
    events_count: number;
    events: {
      event_id: number;
      title: string;
      event_date: string;
      status: string;
      registered: number;
      cancelled: number;
      attended: number;
      attendance_rate: RatioMetric;
    }[];
  };
  tasks_leaders: {
    issued: number;
    issued_prev: number;
    claimed: number;
    submitted: number;
    accepted: number;
    on_time: number;
    late: number;
    on_time_rate: RatioMetric;
    not_submitted: number;
    awaiting_review: number;
    missing_responsible: number;
    leaders_active_count: number;
    avg_review_wait_hours: number | null;
    by_direction: { direction_id: number | null; name: string; count: number }[];
    by_type: { type: string; count: number }[];
  };
  broadcasts: {
    campaigns_count: number;
    campaigns_count_prev: number;
    total_audience: number;
    total_sent: number;
    total_errors: number;
    delivery_rate: RatioMetric;
    campaigns: {
      id: number;
      title: string;
      status: string;
      created_at: string | null;
      audience: number;
      sent: number;
      errors: number;
      acks: number;
    }[];
  };
}

export interface AnalyticsBlockItemsResponse {
  block: EnrichedBlockKey;
  items: { id: number; title: string; status: string; date?: string | null; deadline?: string | null; event_id?: number | null }[];
  has_more: boolean;
  offset: number;
}

export function fetchAnalyticsBlocks(
  period: EnrichedPeriodKind = "7d",
  startDate?: string,
  endDate?: string,
): Promise<AnalyticsBlocksResponse> {
  const params = new URLSearchParams({ period });
  if (period === "custom" && startDate && endDate) {
    params.set("start_date", startDate);
    params.set("end_date", endDate);
  }
  return request<AnalyticsBlocksResponse>(`/api/v1/admin/analytics/blocks?${params.toString()}`);
}

export function fetchAnalyticsBlockItems(
  block: EnrichedBlockKey,
  period: EnrichedPeriodKind = "7d",
  offset = 0,
  limit = 25,
  startDate?: string,
  endDate?: string,
): Promise<AnalyticsBlockItemsResponse> {
  const params = new URLSearchParams({ period, offset: String(offset), limit: String(limit) });
  if (period === "custom" && startDate && endDate) {
    params.set("start_date", startDate);
    params.set("end_date", endDate);
  }
  return request<AnalyticsBlockItemsResponse>(`/api/v1/admin/analytics/blocks/${block}/items?${params.toString()}`);
}

export interface EditableBlock {
  id: string;
  title: string;
  subtitle: string;
  body: string;
  cta_label: string;
  cta_link: string;
  image_url: string;
  visible: boolean;
  order: number;
}

export interface EditableScreen {
  key: string;
  title: string;
  route: string;
  entity_action: string;
  blocks: EditableBlock[];
}

export interface MiniAppEditorState {
  published: EditableScreen[];
  draft: EditableScreen[];
  has_unpublished_changes: boolean;
  history: { id: number; action: string; actor_id: number | null; at: string | null; details: Record<string, unknown> }[];
}

export const fetchMiniAppEditorState = () => request<MiniAppEditorState>("/api/v1/admin/miniapp-editor");

export const saveMiniAppEditorDraft = (screen_key: string, blocks: EditableBlock[]) =>
  request<{ draft: EditableScreen[]; has_unpublished_changes: boolean }>("/api/v1/admin/miniapp-editor/draft", {
    method: "PUT",
    body: JSON.stringify({ screen_key, blocks }),
  });

export const publishMiniAppEditorDraft = () =>
  request<{ published: EditableScreen[]; has_unpublished_changes: boolean }>("/api/v1/admin/miniapp-editor/publish", {
    method: "POST",
  });

export interface BroadcastDraft {
  mode: string;
  audience: string;
  filter_value: string;
  chat_key: string;
  text: string;
  event_id: number | null;
  scheduled_at: string | null;
  updated_at?: string;
}

export interface BroadcastHistoryItem {
  id: number;
  title: string;
  text: string;
  audience_type: string;
  status: string;
  audience_count: number;
  sent: number;
  errors: number;
  scheduled_at: string | null;
  created_at: string | null;
}

export const fetchBroadcastDraft = () => request<{ draft: BroadcastDraft | null }>("/api/v1/admin/broadcast/draft");

export const saveBroadcastDraft = (draft: Omit<BroadcastDraft, "updated_at">) =>
  request<{ draft: BroadcastDraft }>("/api/v1/admin/broadcast/draft", {
    method: "PUT",
    body: JSON.stringify(draft),
  });

export const fetchBroadcastHistory = () => request<BroadcastHistoryItem[]>("/api/v1/admin/broadcast/history");

export interface PublishedBlock extends EditableBlock {
  customized: boolean;
}

export interface PublishedScreen {
  key: string;
  blocks: PublishedBlock[];
}

export const fetchPublishedMiniAppConfig = () =>
  request<{ screens: PublishedScreen[] }>("/api/v1/miniapp-config");
