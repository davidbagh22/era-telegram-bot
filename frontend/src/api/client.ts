import type {
  AnniversaryRegistrationFields,
  CalendarItem,
  EventActivity,
  EventItem, EventSignup,
  EventScope,
  HistoryEntry,
  MissionTemplate,
  TaskItem,
  TaskScope,
  TaskSquad,
} from "../types/activity";
import type { ApiErrorBody, MiniAppAuthResponse, MiniAppUserSummary } from "../types/auth";
import type {
  ActivityFeedEntry,
  RecentRegistration,
  ActivitySubmissionAdmin,
  AnalyticsExcelSection,
  AnalyticsSummary,
  BadgeItem,
  BroadcastAudience,
  BroadcastAudienceOptions,
  BroadcastPreviewCount,
  ChatBroadcastKey,
  ChatGreetingItem,
  ChatHealthResult,
  ChatRegistryItem,
  DashboardData,
  DecisionMutationResult,
  DecisionQueueData,
  DepartmentStructureItem,
  EventActivityAdmin,
  EventDecisionAction,
  EventForModeration,
  AuctionAdmin,
  EventParticipant,
  GoalCreatePayload,
  GoalDecisionAction,
  GoalItem,
  MaintenancePreview,
  MaintenanceResetResult,
  Office,
  OfferAdmin,
  OfferApplicationAction,
  OfferApplicationForReview,
  OperationalEvent,
  OrganizationContactCreatePayload,
  OrganizationContactItem,
  Partner,
  PendingApplication,
  PersonalBroadcastPayload,
  PersonalBroadcastResult,
  ProjectDecisionAction,
  ProjectForModeration,
  RedemptionAdmin,
  RewardAdmin,
  SurveyAdmin,
  SurveyResponseAdmin,
  TaskReviewAction,
  TaskSubmissionForReview,
  TeamPost,
  UserDetail,
  UserListItem,
  UserListResult,
} from "../types/admin";
import type { DailyQuote, HomeSnapshot } from "../types/home";
import type { Leaderboard } from "../types/leaderboard";
import type {
  ActivitySubmission,
  LeaderOpenTask,
  LeaderOverview,
  LeaderTask,
  OpenTaskCreatePayload,
} from "../types/leader";
import type {
  Auction,
  Opportunity,
  OpportunityFacets,
  OpportunityScope,
  OpportunitySort,
  OpportunityState,
  Reward,
  Survey,
  SurveyDetail,
} from "../types/opportunity";
import type { AdminDeletionRequest, DeletionRequest, Profile } from "../types/profile";
import type {
  ProjectDetail,
  ProjectEvent,
  ProjectMember,
  ProjectMilestone,
  ProjectQuestion,
  ProjectRole,
  ProjectScope,
  ProjectSummary,
  ProjectTask,
  ProjectWorkspace,
  TeamMessageResult,
} from "../types/project";

// Empty string means "same origin as the frontend" — set VITE_API_BASE_URL
// when the Mini App is hosted separately from the FastAPI backend.
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

export function fetchLiterature() {
  return authorizedGet<import("../types/leisure").LiteratureCatalog>("/api/v1/literature");
}
export function fetchLiteratureIssue(number: number) {
  return authorizedGet<import("../types/leisure").LiteratureIssue>("/api/v1/literature/" + number);
}
export function setLiteratureSubscription(subscribed: boolean) {
  return authorizedPatch<{ subscribed: boolean }>("/api/v1/literature-subscription", { subscribed });
}
export function fetchGamesCatalog() {
  return authorizedGet<import("../types/leisure").GamesCatalog>("/api/v1/leisure/games");
}
export function fetchTeams(scope: "mine" | "open") {
  return authorizedGet<ProjectSummary[]>("/api/v1/teams?scope=" + scope);
}

// Kept in memory only. Telegram re-supplies fresh initData on every Mini
// App open, so there is no need for a long-lived token in localStorage.
let sessionToken: string | null = null;

export class ApiError extends Error {
  status: number;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
  }
}

// Backend error `detail` values are machine codes (see app/api/v1/*.py),
// not sentences — this is the one place that turns them into Russian text
// for the handful of mutating actions (approve/reject/register/claim/apply)
// that can fail for a reason the user should actually see (someone else
// already decided it, no slots left, etc.), instead of failing silently.
// Not exhaustive by design: an unmapped code still shows a readable
// message with the raw code attached, rather than nothing at all.
const ACTION_ERROR_MESSAGES: Record<string, string> = {
  poster_must_be_image: "Выберите фото в формате JPG, PNG или WEBP.",
  poster_invalid_image: "Файл не похож на изображение. Выберите другое фото.",
  poster_too_large: "Фото должно быть не больше 5 МБ.",
  event_not_publishable: "Это мероприятие уже завершено или отменено.",
  external_registration_only: "Запись на это мероприятие проходит по внешней ссылке организаторов.",
  registration_url_invalid: "Ссылка регистрации должна начинаться с https:// и не содержать пробелов.",

  user_not_found: "Пользователь не найден — возможно, запись уже изменилась.",
  already_approved: "Заявка уже была одобрена ранее.",
  already_rejected: "Заявка уже была отклонена ранее.",
  comment_required: "Добавьте комментарий перед отправкой решения.",
  admin_access_required: "Недостаточно прав администратора для этого действия.",
  reviewer_access_required: "Недостаточно прав для проверки проектов.",
  event_reviewer_access_required: "Недостаточно прав для проверки мероприятий.",
  task_reviewer_access_required: "Недостаточно прав для проверки заданий.",
  offer_reviewer_access_required: "Недостаточно прав для проверки заявок на возможности.",
  leader_access_required: "Недостаточно прав лидера для этого действия.",
  invalid_action: "Такое решение недоступно для текущего статуса — обновите список.",
  project_not_found: "Проект не найден — возможно, его уже удалили.",
  project_review_stale: "Проект уже изменился или рассмотрен. Обновите список и откройте свежую карточку.",
  project_review_version_required: "Обновите список проектов перед отправкой решения.",
  project_review_assigned: "У проекта уже есть другой проверяющий. Попросите его вернуть проект в очередь или обратитесь к администратору.",
  project_self_review: "Автор не может принимать решение по собственному проекту.",
  event_not_found: "Мероприятие не найдено — возможно, его уже удалили.",
  event_not_cancelled: "Мероприятие уже активно — восстанавливать нечего.",
  submission_not_found: "Результат задания не найден — возможно, его уже проверили.",
  application_not_found: "Заявка не найдена — возможно, её уже обработали.",
  opportunity_not_found: "Возможность не найдена — возможно, её уже сняли с публикации.",
  offer_unavailable: "Эта возможность больше недоступна.",
  already_applied: "Вы уже подавали заявку на эту возможность.",
  insufficient_points: "Недостаточно баллов для этой заявки.",
  no_slots: "Свободных мест больше нет.",
  registration_not_found: "Регистрация не найдена — возможно, вы уже отменили её.",
  cannot_change_plans: "Отменить регистрацию уже нельзя — до мероприятия слишком мало времени.",
  closed: "Регистрация на это мероприятие закрыта.",
  anniversary_registration_closed: "Регистрация на годовщину закрыта.",
  anniversary_waitlisted: "Вы в листе ожидания на годовщину.",
  anniversary_profile_incomplete: "Заполните имя, фамилию и организацию.",
  anniversary_invalid_fields: "Проверьте имя, фамилию и организацию. Имя и фамилию укажите буквами.",
  anniversary_registration_required: "Используйте кнопку регистрации на карточке годовщины.",
  already: "Вы уже зарегистрированы на это мероприятие.",
  full: "Свободных мест на это мероприятие больше нет.",
  assignee_not_found: "Участник не найден.",
  not_found: "Не найдено — возможно, запись уже изменилась.",
  task_closed: "Задача уже закрыта.",
  task_full: "Набор помощников на эту задачу уже завершён.",
  already_joined: "Вы уже откликнулись на эту задачу.",
  task_not_found: "Задача не найдена — возможно, её уже удалили.",
  task_already_cancelled: "Задача уже отменена и убрана из очереди.",
  task_already_completed: "Выполненную задачу нельзя удалить из очереди решений.",
  task_not_deleted: "Эту задачу нельзя восстановить — она не была удалена.",
  pending_submission_exists: "Нельзя удалить задачу, пока по ней есть непроверенный ответ участника.",
  decision_not_found: "Пункт решения не найден — возможно, он уже обновлён.",
  decision_already_deleted: "Этот пункт уже удалён из очереди решений.",
  decision_not_deleted: "Этот пункт не был удалён.",
  rate_limited: "Слишком много попыток подряд — подождите немного и попробуйте снова.",
  reward_unavailable: "Эта возможность уже недоступна.",
  already_requested: "Заявка на эту возможность уже отправлена.",
  reward_not_found: "Возможность не найдена — возможно, её уже сняли с публикации.",
  consent_required: "Нужно согласие на передачу контакта команде ЭРА.",
  suggestion_fields_required: "Заполните имя, сферу, почему интересен и способ связи.",
  suggestion_too_long: "Сократите текст предложения — слишком длинные поля.",
  suggestion_rate_limited: "Слишком много предложений за сутки. Попробуйте позже.",
  feature_unavailable: "Раздел экспертов сейчас недоступен.",
};

export function describeActionError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.message.startsWith("missing:")) {
      const labels: Record<string, string> = { title: "название", full_description: "описание", location: "место", participant_limit: "количество мест" };
      return `Заполните: ${error.message.slice(8).split(",").map((key) => labels[key] ?? key).join(", ")}.`;
    }
    return (
      ACTION_ERROR_MESSAGES[error.message] ??
      `Не удалось выполнить действие (код: ${error.message}).`
    );
  }
  return "Не удалось выполнить действие. Проверьте соединение и попробуйте ещё раз.";
}

async function parseErrorDetail(response: Response): Promise<string> {
  try {
    // FastAPI returns validation failures as an array of field issues. Never
    // turn that object into "[object Object]" in an error toast.
    const body = (await response.json()) as ApiErrorBody;
    const detail: unknown = body.detail;
    if (typeof detail === "string") return detail || response.statusText;
    if (Array.isArray(detail)) {
      const issues = detail.filter((item): item is { loc?: unknown; msg?: unknown } =>
        Boolean(item) && typeof item === "object");
      const touches = (field: string) => issues.some((issue) =>
        Array.isArray(issue.loc) && issue.loc.includes(field));
      if (touches("full_name"))
        return "Укажите фамилию, имя и отчество полностью (не менее трёх слов).";
      if (touches("phone"))
        return "Проверьте номер телефона: не менее семи цифр.";
      if (touches("organization"))
        return "Укажите полное название вуза или организации.";
      return "Проверьте заполненные поля и попробуйте ещё раз.";
    }
    if (detail && typeof detail === "object") return "Проверьте введённые данные и повторите действие.";
    return response.statusText || "Не удалось выполнить действие.";
  } catch {
    return response.statusText || "Не удалось выполнить действие.";
  }
}

export async function authenticate(
  initData: string,
  devTelegramId?: number,
): Promise<MiniAppAuthResponse> {
  // All callers, including background analytics, share this guard. Simple
  // reply-keyboard launches have no signed identity; repeating an empty
  // request cannot establish a Telegram session.
  if (!initData && !devTelegramId) throw new ApiError(401, "empty_init_data");
  const response = await fetch(`${API_BASE_URL}/api/v1/miniapp/auth`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    // devTelegramId is a no-op unless the backend has DEV_AUTH_ENABLED set,
    // which app/config.py's assert_safe_for_deployment() refuses to allow
    // on a Render deployment (see PR13) — safe to always include when
    // present in the URL, real Telegram clients never set it.
    body: JSON.stringify({ initData, devTelegramId }),
  });
  if (!response.ok) {
    throw new ApiError(response.status, await parseErrorDetail(response));
  }
  const data = (await response.json()) as MiniAppAuthResponse;
  sessionToken = data.token;
  return data;
}

async function authorizedGet<T>(path: string): Promise<T> {
  if (!sessionToken) {
    throw new ApiError(401, "missing_token");
  }
  const response = await fetch(`${API_BASE_URL}${path}`, {
    cache: "no-store",
    headers: { Authorization: `Bearer ${sessionToken}` },
  });
  if (!response.ok) {
    throw new ApiError(response.status, await parseErrorDetail(response));
  }
  return (await response.json()) as T;
}

async function authorizedSend<T>(
  method: "POST" | "PATCH" | "PUT" | "DELETE",
  path: string,
  body?: unknown,
): Promise<T> {
  if (!sessionToken) {
    throw new ApiError(401, "missing_token");
  }
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${sessionToken}`,
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    throw new ApiError(response.status, await parseErrorDetail(response));
  }
  return (await response.json()) as T;
}

function authorizedPost<T>(path: string, body?: unknown): Promise<T> {
  return authorizedSend<T>("POST", path, body);
}

function authorizedPatch<T>(path: string, body: unknown): Promise<T> {
  return authorizedSend<T>("PATCH", path, body);
}

export function fetchMe(): Promise<MiniAppUserSummary> {
  return authorizedGet<MiniAppUserSummary>("/api/v1/me");
}

export interface UiPreferences {
  accent_color: string | null;
  updated_at: string | null;
}

export function fetchUiPreferences(): Promise<UiPreferences> {
  return authorizedGet<UiPreferences>("/api/v1/me/preferences");
}

export function saveUiPreferences(accentColor: string | null): Promise<UiPreferences> {
  return authorizedSend<UiPreferences>("PUT", "/api/v1/me/preferences", { accent_color: accentColor });
}

export interface PublishedExpert {
  id: number;
  display_name: string;
  title: string | null;
  organization: string | null;
  bio_short: string | null;
  topics: string | null;
  published_at: string | null;
}

/** #616 expert catalog — published profiles only; 404 when platform flag is off. */
export function fetchPublishedExperts(): Promise<PublishedExpert[]> {
  return authorizedGet<PublishedExpert[]>("/api/v1/experts");
}

export interface ExpertSuggestionAck {
  id: number;
  expert_name: string;
  field: string;
  status: string;
  submitted_at: string | null;
}

export interface SuggestExpertPayload {
  expert_name: string;
  field: string;
  why_interesting: string;
  contact_private: string;
  consent_given: boolean;
  links?: string | null;
}

/** Participant/leader nomination — response never includes contact_private. */
export function suggestExpert(payload: SuggestExpertPayload): Promise<ExpertSuggestionAck> {
  return authorizedPost<ExpertSuggestionAck>("/api/v1/experts/suggestions", payload);
}

const H1 = "/api/v1/goals-2027";
const YEAR = "/api/v1/year-goals";
export const yearApi = {
  board: () => authorizedGet<import("../types/yearGoals").YearBoard>(YEAR),
  history: (id: number) => authorizedGet<import("../types/yearGoals").GoalHistory>(`${YEAR}/${id}`),
  add: (id: number, body: { amount: number; note: string; token: string }) => authorizedPost(`${YEAR}/${id}/entries`, body),
  undo: (entry: number) => authorizedSend("DELETE", `${YEAR}/entries/${entry}`),
  save: (body: import("../types/yearGoals").GoalForm, id?: number) => id
    ? authorizedSend("PUT", `${YEAR}/${id}`, { title: body.title, unit: body.unit, start: body.start, target: body.target })
    : authorizedPost(YEAR, body),
  close: (id: number) => authorizedSend("DELETE", `${YEAR}/${id}`),
};

export const goalsApi = {
  exportMine: (start: string, end: string) => authorizedPost<{ sent: boolean; tasks: number; portfolio: number }>(H1 + "/export", { start, end }),
  week: (body: { result: string; next_step: string; help: string; risk?: boolean }) => authorizedPost(H1 + "/week", body),
  minutes: (body: object) => authorizedPost<{ id: number; late: boolean }>(H1 + "/minutes", body),
  decide: (id: number, body: object) => authorizedPost(H1 + "/minutes/" + id + "/decision", body),
  pdf: async (id: number) => {
    if (!sessionToken) throw new ApiError(401, "missing_token");
    const response = await fetch(API_BASE_URL + H1 + "/minutes/" + id + "/pdf", {
      cache: "no-store", headers: { Authorization: "Bearer " + sessionToken },
    });
    if (!response.ok) throw new ApiError(response.status, await parseErrorDetail(response));
    return response.blob();
  },
  link: (key: string, appointment_id: number | null, previous_id: number | null) =>
    authorizedSend("PUT", H1 + "/positions/" + key, { appointment_id, previous_id }),
  announce: (id: number, body: object) =>
    authorizedPost<{ id: number }>(H1 + "/departments/" + id + "/task", body),
  bind: (id: number, target: string) => authorizedPost(H1 + "/departments/" + id + "/chat", { target }),
  configure: (id: number, revision: string, action: "enable" | "pause" | "unbind") =>
    authorizedPatch(H1 + "/departments/" + id + "/chat", { revision, action }),
  community: () => authorizedGet<import("../types/goals2027").Community>(H1 + "/community"),
  dashboard: () => authorizedGet<import("../types/goals2027").Board>(H1 + "/dashboard"),
  assessment: (id: number) =>
    authorizedGet<{ assessment: import("../types/goals2027").Assessment | null; hints?: import("../types/goals2027").Hints }>(
      H1 + "/assessment/" + id),
  teamTask: (id: number, body: { title: string; description: string; deadline: string }) =>
    authorizedPost<{ id: number }>(H1 + "/team/" + id + "/task", body),
  rate: (id: number, ratings: Record<string, number>) =>
    authorizedSend<import("../types/goals2027").Assessment>("PUT", H1 + "/assessment/" + id, ratings),
  outcome: (kind: string, id: number, payload?: { occurred_on: string; reach?: number }) =>
    authorizedSend<{ changed: boolean }>(payload ? "PUT" : "DELETE", H1 + "/outcomes/" + kind + "/" + id, payload),
};

const SPACE = "/api/v1/leader-space";
export const spaceApi = {
  board: () => authorizedGet<import("../types/leaderSpace").Space>(SPACE),
  give: (body: object) => authorizedPost<{ ids: number[] }>(SPACE + "/give", body),
  talk: (id: number) => authorizedGet<{ items: import("../types/leaderSpace").SpaceNote[] }>(SPACE + "/tasks/" + id),
  /** An answer together with a photo or a document. */
  file: async (id: number, action: string, text: string, file: File) => {
    if (!sessionToken) throw new ApiError(401, "missing_token");
    const body = new FormData();
    body.append("action", action);
    body.append("text", text);
    body.append("upload", file);
    const response = await fetch(`${API_BASE_URL}${SPACE}/tasks/${id}/file`, {
      method: "POST", headers: { Authorization: `Bearer ${sessionToken}` }, body,
    });
    if (!response.ok) throw new ApiError(response.status, await parseErrorDetail(response));
  },
  picture: (id: number, key: string) => fetchProjectCoverObjectUrl(`${SPACE}/tasks/${id}/file/${key}`),
  toChat: (id: number, key: string) => authorizedPost(`${SPACE}/tasks/${id}/file/${key}`, {}),
  act: (id: number, body: object) => authorizedPost(SPACE + "/tasks/" + id, body),
  save: (body: object, id?: number) => authorizedSend<{ id: number }>(id ? "PUT" : "POST", SPACE + "/projects" + (id ? "/" + id : ""), body),
  launch: (id: number) => authorizedPost<{ event_id: number | null }>(SPACE + "/projects/" + id + "/launch", {}),
  close: (id: number, text: string) => authorizedPost(SPACE + "/projects/" + id + "/close", { text }),
};

export function fetchHome(): Promise<HomeSnapshot> {
  return authorizedGet<HomeSnapshot>("/api/v1/home");
}

export function fetchDailyQuote(): Promise<DailyQuote> {
  return authorizedGet<DailyQuote>("/api/v1/home/daily-quote");
}

// Mini App equivalent of the Bot's "🏆 Рейтинг" (cabinet:rating) — see
// app/services/leaderboard_service.py.
export function fetchLeaderboard(seasonId?: string): Promise<Leaderboard> {
  return authorizedGet<Leaderboard>("/api/v1/leaderboard" + (seasonId ? `?season_id=${encodeURIComponent(seasonId)}` : ""));
}

export interface RankingSeason { id: string; title: string; starts_at: string; ends_at: string; timezone: string; rules: string; status: string }
export function fetchRankingSeasons(): Promise<RankingSeason[]> { return authorizedGet<RankingSeason[]>("/api/v1/ranking-seasons"); }

// DELTA ToR §52-54: Топ недели widget on Home — always the fixed top-5.
export function fetchWeeklyLeaderboard(): Promise<Leaderboard> {
  return authorizedGet<Leaderboard>("/api/v1/leaderboard/weekly");
}

export function fetchEvents(scope: EventScope): Promise<EventItem[]> {
  return authorizedGet<EventItem[]>(`/api/v1/events?scope=${scope}`);
}

export function registerForEvent(eventId: number, fields?: EventSignup): Promise<EventItem> {
  return authorizedPost<EventItem>(`/api/v1/events/${eventId}/register`, fields);
}

export function registerForAnniversary(
  eventId: number,
  fields: Partial<AnniversaryRegistrationFields> = {},
): Promise<EventItem> {
  return authorizedPost<EventItem>(`/api/v1/events/${eventId}/anniversary-rsvp`, fields);
}

export function cancelEventRegistration(eventId: number): Promise<EventItem> {
  return authorizedPost<EventItem>(`/api/v1/events/${eventId}/cancel`);
}

// Event Activities — proof-of-participation tasks tied to a completed
// event. Submitting proof (photo/link/text/file) stays a Bot-only FSM
// (same handoff as task submission — see TaskOut.submit_deep_link),
// so this only ever lists status and hands off to submit_deep_link.
export function fetchEventActivities(eventId: number): Promise<EventActivity[]> {
  return authorizedGet<EventActivity[]>(`/api/v1/events/${eventId}/activities`);
}

export function fetchTasks(scope: TaskScope): Promise<TaskItem[]> {
  return authorizedGet<TaskItem[]>(`/api/v1/tasks?scope=${scope}`);
}

export function claimTask(taskId: number): Promise<TaskItem> {
  return authorizedPost<TaskItem>(`/api/v1/tasks/${taskId}/claim`);
}

export function fetchTaskSquad(taskId: number): Promise<TaskSquad> {
  return authorizedGet<TaskSquad>(`/api/v1/tasks/${taskId}/squad`);
}

export function confirmTaskSquadPlan(taskId: number): Promise<TaskSquad> {
  return authorizedPost<TaskSquad>(`/api/v1/tasks/${taskId}/squad/confirm-plan`);
}

export function assignTaskSubtask(
  taskId: number,
  subtaskId: number,
  assigneeId: number | null,
): Promise<TaskSquad> {
  return authorizedPatch<TaskSquad>(`/api/v1/tasks/${taskId}/squad/subtasks/${subtaskId}`, {
    assignee_id: assigneeId,
  });
}

// Community Mission templates (DELTA ToR §13) — leader/admin only, used to
// make the 26 authored missions actually reachable by launching them into
// real Task rows.
export function fetchMissionTemplates(): Promise<MissionTemplate[]> {
  return authorizedGet<MissionTemplate[]>("/api/v1/tasks/missions/templates");
}

export function launchMission(templateId: number): Promise<TaskItem> {
  return authorizedPost<TaskItem>(`/api/v1/tasks/missions/${templateId}/launch`);
}

export function launchAllMissions(): Promise<TaskItem[]> {
  return authorizedPost<TaskItem[]>("/api/v1/tasks/missions/launch-all");
}

export function fetchCalendar(): Promise<CalendarItem[]> {
  return authorizedGet<CalendarItem[]>("/api/v1/activity/calendar");
}

export function fetchHistory(): Promise<HistoryEntry[]> {
  return authorizedGet<HistoryEntry[]>("/api/v1/activity/history");
}

export function fetchProjects(scope: ProjectScope): Promise<ProjectSummary[]> {
  return authorizedGet<ProjectSummary[]>(`/api/v1/projects?scope=${scope}`);
}

export function fetchProjectQuestions(): Promise<ProjectQuestion[]> {
  return authorizedGet<ProjectQuestion[]>("/api/v1/projects/questions");
}

export function fetchProject(projectId: number): Promise<ProjectDetail> {
  return authorizedGet<ProjectDetail>(`/api/v1/projects/${projectId}`);
}

export async function uploadProjectCover(projectId: number, file: File): Promise<ProjectDetail> {
  if (!sessionToken) throw new ApiError(401, "missing_token");
  const body = new FormData();
  body.append("upload", file);
  const response = await fetch(`${API_BASE_URL}/api/v1/projects/${projectId}/cover`, {
    method: "POST",
    headers: { Authorization: `Bearer ${sessionToken}` },
    body,
  });
  if (!response.ok) throw new ApiError(response.status, await parseErrorDetail(response));
  return (await response.json()) as ProjectDetail;
}

export function removeProjectCover(projectId: number): Promise<ProjectDetail> {
  return authorizedPost<ProjectDetail>(`/api/v1/projects/${projectId}/cover/remove`);
}

export async function fetchProjectCoverObjectUrl(coverUrl: string): Promise<string> {
  if (!sessionToken) throw new ApiError(401, "missing_token");
  const response = await fetch(`${API_BASE_URL}${coverUrl}`, {
    headers: { Authorization: `Bearer ${sessionToken}` },
  });
  if (!response.ok) throw new ApiError(response.status, await parseErrorDetail(response));
  return URL.createObjectURL(await response.blob());
}

export function createProject(idea: string): Promise<ProjectDetail> {
  return authorizedPost<ProjectDetail>("/api/v1/projects", { idea });
}

export function updateProject(
  projectId: number,
  answers: Record<string, string>,
): Promise<ProjectDetail> {
  return authorizedPatch<ProjectDetail>(`/api/v1/projects/${projectId}`, { answers });
}

export function submitProject(projectId: number): Promise<ProjectDetail> {
  return authorizedPost<ProjectDetail>(`/api/v1/projects/${projectId}/submit`);
}

export function cancelProject(projectId: number): Promise<ProjectDetail> {
  return authorizedPost<ProjectDetail>(`/api/v1/projects/${projectId}/cancel`);
}

export function fetchProjectWorkspace(projectId: number): Promise<ProjectWorkspace> {
  return authorizedGet<ProjectWorkspace>(`/api/v1/projects/${projectId}/workspace`);
}

export function createProjectRole(
  projectId: number,
  payload: { title: string; description?: string; requirements?: string; capacity?: number },
): Promise<ProjectRole> {
  return authorizedPost<ProjectRole>(`/api/v1/projects/${projectId}/workspace/roles`, payload);
}

export function setProjectRoleStatus(
  projectId: number,
  roleId: number,
  status: "open" | "closed",
): Promise<ProjectRole> {
  return authorizedPatch<ProjectRole>(`/api/v1/projects/${projectId}/workspace/roles/${roleId}`, {
    status,
  });
}

export function applyToProjectRole(
  projectId: number,
  payload: { role_id?: number; text?: string },
): Promise<ProjectMember> {
  return authorizedPost<ProjectMember>(
    `/api/v1/projects/${projectId}/workspace/applications`,
    payload,
  );
}

export function approveProjectApplication(
  projectId: number,
  memberId: number,
): Promise<ProjectMember> {
  return authorizedPost<ProjectMember>(
    `/api/v1/projects/${projectId}/workspace/applications/${memberId}/approve`,
  );
}

export function rejectProjectApplication(
  projectId: number,
  memberId: number,
): Promise<ProjectMember> {
  return authorizedPost<ProjectMember>(
    `/api/v1/projects/${projectId}/workspace/applications/${memberId}/reject`,
  );
}

export function addProjectMember(
  projectId: number,
  payload: { user_id: number; role_id?: number },
): Promise<ProjectMember> {
  return authorizedPost<ProjectMember>(`/api/v1/projects/${projectId}/workspace/members`, payload);
}

export function changeProjectMemberRole(
  projectId: number,
  memberId: number,
  roleId?: number,
): Promise<ProjectMember> {
  return authorizedPatch<ProjectMember>(
    `/api/v1/projects/${projectId}/workspace/members/${memberId}`,
    { role_id: roleId },
  );
}

export function confirmProjectContribution(
  projectId: number,
  memberId: number,
  payload: { summary: string; result?: string },
): Promise<ProjectMember> {
  return authorizedPost<ProjectMember>(
    `/api/v1/projects/${projectId}/workspace/members/${memberId}/contribution/confirm`,
    payload,
  );
}

export function createProjectMilestone(
  projectId: number,
  payload: {
    title: string;
    description?: string;
    deadline?: string;
    responsible_id?: number;
  },
): Promise<ProjectMilestone> {
  return authorizedPost<ProjectMilestone>(
    `/api/v1/projects/${projectId}/workspace/milestones`,
    payload,
  );
}

export function setProjectMilestoneStatus(
  projectId: number,
  milestoneId: number,
  status: "pending" | "in_progress" | "blocked" | "completed",
): Promise<ProjectMilestone> {
  return authorizedPatch<ProjectMilestone>(
    `/api/v1/projects/${projectId}/workspace/milestones/${milestoneId}`,
    { status },
  );
}

export function createProjectTask(
  projectId: number,
  payload: {
    title: string;
    description: string;
    deadline: string;
    assignee_id?: number;
    points?: number;
  },
): Promise<ProjectTask> {
  return authorizedPost<ProjectTask>(`/api/v1/projects/${projectId}/workspace/tasks`, payload);
}

export function assignProjectTask(
  projectId: number,
  taskId: number,
  assigneeId?: number,
): Promise<ProjectTask> {
  return authorizedPost<ProjectTask>(
    `/api/v1/projects/${projectId}/workspace/tasks/${taskId}/assign`,
    { assignee_id: assigneeId },
  );
}

export function linkProjectEvent(projectId: number, eventId: number): Promise<ProjectEvent> {
  return authorizedPost<ProjectEvent>(
    `/api/v1/projects/${projectId}/workspace/events/${eventId}/link`,
  );
}

export function messageProjectTeam(projectId: number, text: string): Promise<TeamMessageResult> {
  return authorizedPost<TeamMessageResult>(`/api/v1/projects/${projectId}/workspace/team/message`, {
    text,
  });
}

export interface OpportunityFilters {
  scope: OpportunityScope;
  issuer?: string | null;
  type?: string | null;
  category?: string | null;
  state?: OpportunityState | null;
  sort?: OpportunitySort;
}

export function fetchOpportunities(filters: OpportunityFilters): Promise<Opportunity[]> {
  const params = new URLSearchParams({ scope: filters.scope });
  if (filters.issuer) params.set("issuer", filters.issuer);
  if (filters.type) params.set("type", filters.type);
  if (filters.category) params.set("category", filters.category);
  if (filters.state) params.set("state", filters.state);
  if (filters.sort) params.set("sort", filters.sort);
  return authorizedGet<Opportunity[]>(`/api/v1/opportunities?${params.toString()}`);
}

export function fetchOpportunityFacets(): Promise<OpportunityFacets> {
  return authorizedGet<OpportunityFacets>("/api/v1/opportunities/facets");
}

export function fetchOpportunity(offerId: number): Promise<Opportunity> {
  return authorizedGet<Opportunity>(`/api/v1/opportunities/${offerId}`);
}

export function applyToOpportunity(offerId: number): Promise<Opportunity> {
  return authorizedPost<Opportunity>(`/api/v1/opportunities/${offerId}/apply`);
}

export function saveOpportunity(offerId: number): Promise<Opportunity> {
  return authorizedPost<Opportunity>(`/api/v1/opportunities/${offerId}/save`);
}

export function unsaveOpportunity(offerId: number): Promise<Opportunity> {
  return authorizedPost<Opportunity>(`/api/v1/opportunities/${offerId}/unsave`);
}

// Points-based auctions — the participant-facing half of
// app/handlers/participant/auction_block17.py. Distinct from offers above:
// the cost is whatever the winning bid turns out to be, decided only
// after bidding closes and an admin confirms a winner.
export function fetchAuctions(): Promise<Auction[]> {
  return authorizedGet<Auction[]>("/api/v1/auctions");
}

export function fetchAuction(auctionId: number): Promise<Auction> {
  return authorizedGet<Auction>(`/api/v1/auctions/${auctionId}`);
}

export function placeBid(auctionId: number, amount: number): Promise<Auction> {
  return authorizedPost<Auction>(`/api/v1/auctions/${auctionId}/bid`, { amount });
}

// Surveys — the participant-facing half of
// app/handlers/participant/surveys.py. The Bot answers one question at a
// time in chat; the Mini App collects every answer in a single form.
export function fetchSurveys(): Promise<Survey[]> {
  return authorizedGet<Survey[]>("/api/v1/surveys");
}

export function fetchSurvey(surveyId: number): Promise<SurveyDetail> {
  return authorizedGet<SurveyDetail>(`/api/v1/surveys/${surveyId}`);
}

export function submitSurvey(surveyId: number, answers: string[]): Promise<Survey> {
  return authorizedPost<Survey>(`/api/v1/surveys/${surveyId}/submit`, { answers });
}

// Points-shop catalog — the participant-facing half of the reward_*
// handlers in app/handlers/participant/growth.py. Distinct from Auctions:
// a reward's cost is fixed up front, and every redemption goes through an
// admin reply before points are ever debited.
export function fetchRewards(): Promise<Reward[]> {
  return authorizedGet<Reward[]>("/api/v1/rewards");
}

export function redeemReward(rewardId: number): Promise<Reward> {
  return authorizedPost<Reward>(`/api/v1/rewards/${rewardId}/redeem`);
}

export function fetchAdminDashboard(): Promise<DashboardData> {
  return authorizedGet<DashboardData>("/api/v1/admin/dashboard");
}

export function fetchRecentRegistrations(limit = 5): Promise<RecentRegistration[]> {
  return authorizedGet<RecentRegistration[]>(`/api/v1/admin/events/recent-registrations?limit=${limit}`);
}

export function fetchAdminDecisionQueue(): Promise<DecisionQueueData> {
  return authorizedGet<DecisionQueueData>("/api/v1/admin/decision-queue");
}

export function deleteAdminDecisionItem(itemId: number, reason = ""): Promise<DecisionMutationResult> {
  return authorizedSend<DecisionMutationResult>(
    "DELETE",
    `/api/v1/admin/decision-queue/decisions/${itemId}`,
    reason.trim() ? { reason: reason.trim() } : {},
  );
}

export function restoreAdminDecisionItem(itemId: number): Promise<DecisionMutationResult> {
  return authorizedPost<DecisionMutationResult>(`/api/v1/admin/decision-queue/decisions/${itemId}/restore`);
}

export function deleteAdminDecisionTask(taskId: number, reason = ""): Promise<DecisionMutationResult> {
  return authorizedSend<DecisionMutationResult>(
    "DELETE",
    `/api/v1/admin/decision-queue/tasks/${taskId}`,
    reason.trim() ? { reason: reason.trim() } : {},
  );
}

export function restoreAdminDecisionTask(taskId: number): Promise<DecisionMutationResult> {
  return authorizedPost<DecisionMutationResult>(`/api/v1/admin/decision-queue/tasks/${taskId}/restore`);
}

export function fetchRecentActivity(): Promise<ActivityFeedEntry[]> {
  return authorizedGet<ActivityFeedEntry[]>("/api/v1/admin/recent-activity");
}

export function fetchAdminAnalyticsSummary(): Promise<AnalyticsSummary> {
  return authorizedGet<AnalyticsSummary>("/api/v1/admin/analytics");
}

export async function downloadAnalyticsExcel(section: AnalyticsExcelSection): Promise<Blob> {
  if (!sessionToken) {
    throw new ApiError(401, "missing_token");
  }
  const response = await fetch(`${API_BASE_URL}/api/v1/admin/analytics/export.xlsx?section=${section}`, {
    headers: { Authorization: `Bearer ${sessionToken}` },
  });
  if (!response.ok) {
    throw new ApiError(response.status, await parseErrorDetail(response));
  }
  return response.blob();
}

// Admin tools — monthly goals, organization contacts, department structure,
// chat greetings. See app/api/v1/admin.py's "Admin tools" section.
export function fetchAdminGoals(): Promise<GoalItem[]> {
  return authorizedGet<GoalItem[]>("/api/v1/admin/goals");
}

export function createGoal(payload: GoalCreatePayload): Promise<GoalItem> {
  return authorizedPost<GoalItem>("/api/v1/admin/goals", payload);
}

export function decideGoal(goalId: number, action: GoalDecisionAction): Promise<GoalItem> {
  return authorizedPost<GoalItem>(`/api/v1/admin/goals/${goalId}/${action}`);
}

export function fetchOrganizationContacts(): Promise<OrganizationContactItem[]> {
  return authorizedGet<OrganizationContactItem[]>("/api/v1/admin/organization-contacts");
}

export function createOrganizationContact(
  payload: OrganizationContactCreatePayload,
): Promise<OrganizationContactItem> {
  return authorizedPost<OrganizationContactItem>("/api/v1/admin/organization-contacts", payload);
}

export function archiveOrganizationContact(contactId: number): Promise<OrganizationContactItem> {
  return authorizedPost<OrganizationContactItem>(`/api/v1/admin/organization-contacts/${contactId}/archive`);
}

export function fetchDepartmentStructure(): Promise<DepartmentStructureItem[]> {
  return authorizedGet<DepartmentStructureItem[]>("/api/v1/admin/departments/structure");
}

export function updateDepartmentDescription(
  departmentId: number,
  description: string,
): Promise<DepartmentStructureItem> {
  return authorizedPatch<DepartmentStructureItem>(`/api/v1/admin/departments/${departmentId}/description`, {
    description,
  });
}

export function fetchChatGreetings(): Promise<ChatGreetingItem[]> {
  return authorizedGet<ChatGreetingItem[]>("/api/v1/admin/chat-greetings");
}

export function updateChatGreetingText(greetingId: number, text: string): Promise<ChatGreetingItem> {
  return authorizedPatch<ChatGreetingItem>(`/api/v1/admin/chat-greetings/${greetingId}/text`, { text });
}

export function toggleChatGreeting(greetingId: number): Promise<ChatGreetingItem> {
  return authorizedPost<ChatGreetingItem>(`/api/v1/admin/chat-greetings/${greetingId}/toggle`);
}

export function fetchChatRegistry(): Promise<ChatRegistryItem[]> {
  return authorizedGet<ChatRegistryItem[]>("/api/v1/admin/chats");
}

export function runChatsHealthCheck(): Promise<ChatHealthResult[]> {
  return authorizedPost<ChatHealthResult[]>("/api/v1/admin/chats/health-check");
}

export function publishChatFaq(): Promise<{ ok: boolean; pinned: boolean }> {
  return authorizedPost<{ ok: boolean; pinned: boolean }>("/api/v1/admin/chats/faq/publish");
}

export function fetchBroadcastAudienceOptions(): Promise<BroadcastAudienceOptions> {
  return authorizedGet<BroadcastAudienceOptions>("/api/v1/admin/broadcast/audience-options");
}

export function fetchBroadcastPreviewCount(
  audience: BroadcastAudience,
  filterValue: string | null,
): Promise<BroadcastPreviewCount> {
  const params = new URLSearchParams({ audience });
  if (filterValue) {
    params.set("filter_value", filterValue);
  }
  return authorizedGet<BroadcastPreviewCount>(`/api/v1/admin/broadcast/preview-count?${params.toString()}`);
}

export function sendPersonalBroadcast(payload: PersonalBroadcastPayload): Promise<PersonalBroadcastResult> {
  return authorizedPost<PersonalBroadcastResult>("/api/v1/admin/broadcast", payload);
}

export function sendChatBroadcast(chatKey: ChatBroadcastKey, text: string): Promise<{ ok: boolean }> {
  return authorizedPost<{ ok: boolean }>("/api/v1/admin/broadcast/chat", { chat_key: chatKey, text });
}

export function fetchMaintenancePreview(): Promise<MaintenancePreview> {
  return authorizedGet<MaintenancePreview>("/api/v1/admin/maintenance/preview");
}

export function runMaintenanceReset(confirmationPhrase: string): Promise<MaintenanceResetResult> {
  return authorizedPost<MaintenanceResetResult>("/api/v1/admin/maintenance/reset", {
    confirmation_phrase: confirmationPhrase,
  });
}

export function fetchAdminApplications(): Promise<PendingApplication[]> {
  return authorizedGet<PendingApplication[]>("/api/v1/admin/applications");
}

export function approveApplication(userId: number): Promise<PendingApplication> {
  return authorizedPost<PendingApplication>(`/api/v1/admin/applications/${userId}/approve`);
}

export function rejectApplication(userId: number, comment: string): Promise<PendingApplication> {
  return authorizedPost<PendingApplication>(`/api/v1/admin/applications/${userId}/reject`, {
    comment,
  });
}

export function requestApplicationInfo(
  userId: number,
  comment: string,
): Promise<PendingApplication> {
  return authorizedPost<PendingApplication>(
    `/api/v1/admin/applications/${userId}/request-info`,
    { comment },
  );
}

export function fetchAdminProjects(): Promise<ProjectForModeration[]> {
  return authorizedGet<ProjectForModeration[]>("/api/v1/admin/projects");
}

export function decideProject(
  projectId: number,
  action: ProjectDecisionAction,
  comment: string,
  expectedVersion: string,
): Promise<ProjectForModeration> {
  return authorizedPost<ProjectForModeration>(`/api/v1/admin/projects/${projectId}/decide`, {
    action,
    comment,
    expected_version: expectedVersion,
  });
}

export function fetchAdminEvents(): Promise<EventForModeration[]> {
  return authorizedGet<EventForModeration[]>("/api/v1/admin/events");
}

export function decideEvent(
  eventId: number,
  action: EventDecisionAction,
  comment: string,
): Promise<EventForModeration> {
  return authorizedPost<EventForModeration>(`/api/v1/admin/events/${eventId}/decide`, {
    action,
    comment,
  });
}

export function fetchAdminTaskSubmissions(): Promise<TaskSubmissionForReview[]> {
  return authorizedGet<TaskSubmissionForReview[]>("/api/v1/admin/task-submissions");
}

export function decideTaskSubmission(
  submissionId: number,
  action: TaskReviewAction,
  comment: string,
): Promise<TaskSubmissionForReview> {
  return authorizedPost<TaskSubmissionForReview>(
    `/api/v1/admin/task-submissions/${submissionId}/decide`,
    { action, comment },
  );
}

export function fetchAdminOfferApplications(): Promise<OfferApplicationForReview[]> {
  return authorizedGet<OfferApplicationForReview[]>("/api/v1/admin/offer-applications");
}

export function decideOfferApplication(
  applicationId: number,
  action: OfferApplicationAction,
): Promise<OfferApplicationForReview> {
  return authorizedPost<OfferApplicationForReview>(
    `/api/v1/admin/offer-applications/${applicationId}/decide`,
    { action },
  );
}

// "Looking for a team" post moderation (app/handlers/admin/projects_block5_team.py) —
// distinct from the in-app ProjectWorkspace roles/applications: this broadcasts
// to the general Telegram chat.
export function fetchTeamPosts(): Promise<TeamPost[]> {
  return authorizedGet<TeamPost[]>("/api/v1/admin/projects/team-posts");
}

export function prepareTeamPost(projectId: number): Promise<TeamPost> {
  return authorizedPost<TeamPost>(`/api/v1/admin/projects/${projectId}/team-post/prepare`);
}

export function editTeamPost(projectId: number, text: string): Promise<TeamPost> {
  return authorizedPost<TeamPost>(`/api/v1/admin/projects/${projectId}/team-post/edit`, { text });
}

export function rejectTeamPost(projectId: number): Promise<TeamPost> {
  return authorizedPost<TeamPost>(`/api/v1/admin/projects/${projectId}/team-post/reject`);
}

export function publishTeamPost(projectId: number): Promise<TeamPost> {
  return authorizedPost<TeamPost>(`/api/v1/admin/projects/${projectId}/team-post/publish`);
}

// Post-moderation event operations (app/handlers/admin/event_registration_block14.py) —
// participants, attendance, points, for events already approved/published.
export function fetchOperationalEvents(): Promise<OperationalEvent[]> {
  return authorizedGet<OperationalEvent[]>("/api/v1/admin/events/operational");
}

export function fetchEventParticipants(eventId: number): Promise<EventParticipant[]> {
  return authorizedGet<EventParticipant[]>(`/api/v1/admin/events/${eventId}/participants`);
}

export function setEventAttendance(
  eventId: number,
  registrationId: number,
  attended: boolean,
): Promise<EventParticipant> {
  return authorizedPost<EventParticipant>(
    `/api/v1/admin/events/${eventId}/registrations/${registrationId}/attendance`,
    { attended },
  );
}

export function awardEventAttendancePoints(eventId: number): Promise<{ awarded_count: number }> {
  return authorizedPost(`/api/v1/admin/events/${eventId}/award-attendance-points`);
}

// Event Activities — the admin half (create/send/review) of the *live*
// handlers ported in app/services/event_activity_service.py (see that
// file's docstring for the router-precedence investigation behind
// "live", not app/handlers/admin/panel.py's own dead code).
export function fetchAdminEventActivities(eventId: number): Promise<EventActivityAdmin[]> {
  return authorizedGet<EventActivityAdmin[]>(`/api/v1/admin/events/${eventId}/activities`);
}

export function createEventActivities(
  eventId: number,
  lines: string,
): Promise<{ created: number; rejected: number; activities: EventActivityAdmin[] }> {
  return authorizedPost(`/api/v1/admin/events/${eventId}/activities`, { lines });
}

export function sendEventActivities(eventId: number): Promise<{ sent: number }> {
  return authorizedPost(`/api/v1/admin/events/${eventId}/activities/send`);
}

export function fetchAdminActivitySubmissions(): Promise<ActivitySubmissionAdmin[]> {
  return authorizedGet<ActivitySubmissionAdmin[]>("/api/v1/admin/activities/submissions");
}

export function decideActivitySubmission(
  submissionId: number,
  action: "approve" | "reject",
): Promise<ActivitySubmissionAdmin> {
  return authorizedPost<ActivitySubmissionAdmin>(
    `/api/v1/admin/activities/submissions/${submissionId}/decide`,
    { action },
  );
}

// Partner + offer catalog management (app/handlers/admin/partners_admin.py,
// the create/list/toggle/archive half of partner_offers_block16.py) —
// distinct from offer-application review above, which only ever reviewed
// applications to offers that already existed.
export function fetchAdminPartners(): Promise<Partner[]> {
  return authorizedGet<Partner[]>("/api/v1/admin/partners");
}

export function createPartner(payload: {
  name: string;
  description: string;
  source_url?: string;
}): Promise<Partner> {
  return authorizedPost<Partner>("/api/v1/admin/partners", payload);
}

export function setPartnerActive(partnerId: number, active: boolean): Promise<Partner> {
  return authorizedPost<Partner>(`/api/v1/admin/partners/${partnerId}/active`, { active });
}

export function archivePartner(partnerId: number): Promise<Partner> {
  return authorizedPost<Partner>(`/api/v1/admin/partners/${partnerId}/archive`);
}

export function fetchAdminOffers(): Promise<OfferAdmin[]> {
  return authorizedGet<OfferAdmin[]>("/api/v1/admin/offers");
}

export function createOffer(payload: {
  partner_id: number;
  title: string;
  description: string;
  point_cost: number;
  quantity?: number | null;
  expires_at?: string | null;
  instruction?: string;
  source_url?: string;
}): Promise<OfferAdmin> {
  return authorizedPost<OfferAdmin>("/api/v1/admin/offers", payload);
}

export function setOfferActive(offerId: number, active: boolean): Promise<OfferAdmin> {
  return authorizedPost<OfferAdmin>(`/api/v1/admin/offers/${offerId}/active`, { active });
}

export function archiveOffer(offerId: number): Promise<OfferAdmin> {
  return authorizedPost<OfferAdmin>(`/api/v1/admin/offers/${offerId}/archive`);
}

// Admin auction management (app/handlers/admin/auction_block17.py) —
// create lots, confirm the winner once bidding closes, mark a lot
// delivered, or cancel it without a winner.
export function fetchAdminAuctions(): Promise<AuctionAdmin[]> {
  return authorizedGet<AuctionAdmin[]>("/api/v1/admin/auctions");
}

export function createAuction(payload: {
  title: string;
  description: string;
  minimum_bid: number;
  bid_step: number;
  ends_at: string;
}): Promise<AuctionAdmin> {
  return authorizedPost<AuctionAdmin>("/api/v1/admin/auctions", payload);
}

export function confirmAuctionWinner(auctionId: number): Promise<AuctionAdmin> {
  return authorizedPost<AuctionAdmin>(`/api/v1/admin/auctions/${auctionId}/confirm-winner`);
}

export function deliverAuction(auctionId: number): Promise<AuctionAdmin> {
  return authorizedPost<AuctionAdmin>(`/api/v1/admin/auctions/${auctionId}/deliver`);
}

export function cancelAuction(auctionId: number): Promise<AuctionAdmin> {
  return authorizedPost<AuctionAdmin>(`/api/v1/admin/auctions/${auctionId}/cancel`);
}

// Admin survey management (app/handlers/admin/surveys_analytics.py) —
// create/edit/send/archive a survey and view its responses. Excel export
// of results is not ported yet; it remains a Bot-only capability for now.
export function fetchAdminSurveys(): Promise<SurveyAdmin[]> {
  return authorizedGet<SurveyAdmin[]>("/api/v1/admin/surveys");
}

export function getOrCreateMonthlySurvey(): Promise<SurveyAdmin> {
  return authorizedPost<SurveyAdmin>("/api/v1/admin/surveys/monthly");
}

export function createSurvey(payload: {
  title: string;
  description: string | null;
  questions: string[];
}): Promise<SurveyAdmin> {
  return authorizedPost<SurveyAdmin>("/api/v1/admin/surveys", payload);
}

export function updateSurvey(
  surveyId: number,
  payload: { title: string; description: string | null; questions: string[] },
): Promise<SurveyAdmin> {
  return authorizedPost<SurveyAdmin>(`/api/v1/admin/surveys/${surveyId}/edit`, payload);
}

export function archiveSurvey(surveyId: number): Promise<SurveyAdmin> {
  return authorizedPost<SurveyAdmin>(`/api/v1/admin/surveys/${surveyId}/archive`);
}

export function sendSurvey(surveyId: number): Promise<SurveyAdmin> {
  return authorizedPost<SurveyAdmin>(`/api/v1/admin/surveys/${surveyId}/send`);
}

export function fetchSurveyResponses(surveyId: number): Promise<SurveyResponseAdmin[]> {
  return authorizedGet<SurveyResponseAdmin[]>(`/api/v1/admin/surveys/${surveyId}/responses`);
}

// Admin rewards/redemptions management (the admin:reward*/admin:redemption*
// handlers in app/handlers/admin/panel.py) — create/disable a reward, then
// answer a redemption request before confirming the exchange or rejecting it.
export function fetchAdminRewards(): Promise<RewardAdmin[]> {
  return authorizedGet<RewardAdmin[]>("/api/v1/admin/rewards");
}

export function createReward(payload: {
  name: string;
  description: string;
  point_cost: number;
  quantity: number | null;
}): Promise<RewardAdmin> {
  return authorizedPost<RewardAdmin>("/api/v1/admin/rewards", payload);
}

export function disableReward(rewardId: number): Promise<RewardAdmin> {
  return authorizedPost<RewardAdmin>(`/api/v1/admin/rewards/${rewardId}/disable`);
}

export function fetchAdminRedemptions(): Promise<RedemptionAdmin[]> {
  return authorizedGet<RedemptionAdmin[]>("/api/v1/admin/redemptions");
}

export function answerRedemption(redemptionId: number, answer: string): Promise<RedemptionAdmin> {
  return authorizedPost<RedemptionAdmin>(`/api/v1/admin/redemptions/${redemptionId}/answer`, { answer });
}

export function exchangeRedemption(redemptionId: number): Promise<RedemptionAdmin> {
  return authorizedPost<RedemptionAdmin>(`/api/v1/admin/redemptions/${redemptionId}/exchange`);
}

export function rejectRedemption(redemptionId: number): Promise<RedemptionAdmin> {
  return authorizedPost<RedemptionAdmin>(`/api/v1/admin/redemptions/${redemptionId}/reject`);
}

export interface AdminUsersQuery {
  query?: string;
  role?: string;
  includeArchived?: boolean;
  limit?: number;
  offset?: number;
}

export function fetchAdminUsers(params: AdminUsersQuery = {}): Promise<UserListResult> {
  const search = new URLSearchParams();
  if (params.query) search.set("query", params.query);
  if (params.role) search.set("role", params.role);
  if (params.includeArchived) search.set("include_archived", "true");
  if (params.limit) search.set("limit", String(params.limit));
  if (params.offset) search.set("offset", String(params.offset));
  const qs = search.toString();
  return authorizedGet<UserListResult>(`/api/v1/admin/users${qs ? `?${qs}` : ""}`);
}

export function fetchAdminUserDetail(userId: number): Promise<UserDetail> {
  return authorizedGet<UserDetail>(`/api/v1/admin/users/${userId}`);
}

export function changeUserRole(userId: number, role: string): Promise<UserDetail> {
  return authorizedPost<UserDetail>(`/api/v1/admin/users/${userId}/role`, { role });
}

export function setUserBlocked(userId: number, blocked: boolean): Promise<UserDetail> {
  return authorizedPost<UserDetail>(`/api/v1/admin/users/${userId}/block`, { blocked });
}

export function setUserArchived(userId: number, archived: boolean): Promise<UserDetail> {
  return authorizedPost<UserDetail>(`/api/v1/admin/users/${userId}/archive`, { archived });
}

export function toggleUserPermission(
  userId: number,
  permission: string,
): Promise<{ permission: string; enabled: boolean }> {
  return authorizedPost(`/api/v1/admin/users/${userId}/permissions/${permission}`);
}

export function awardUserPoints(
  userId: number,
  amount: number,
  reason: string,
  confirm = false,
): Promise<{ balance: number }> {
  return authorizedPost(`/api/v1/admin/users/${userId}/points`, { amount, reason, confirm });
}

export function awardUserBadge(userId: number, badgeId: number, reason: string): Promise<BadgeItem> {
  return authorizedPost(`/api/v1/admin/users/${userId}/badges/${badgeId}`, { reason });
}

// "Должности и ответственность" (app/handlers/admin/offices_management.py
// + the office_assign/office_remove/office_new handlers in panel.py).
export function fetchAdminOffices(): Promise<Office[]> {
  return authorizedGet<Office[]>("/api/v1/admin/offices");
}

export function createOffice(
  title: string,
  description: string,
  permissionTemplate: string[] = [],
): Promise<Office> {
  return authorizedPost<Office>("/api/v1/admin/offices", {
    title,
    description,
    permission_template: permissionTemplate,
  });
}

export function updateOffice(
  officeId: number,
  payload: { title?: string; description?: string; permission_template?: string[] },
): Promise<Office> {
  return authorizedPost<Office>(`/api/v1/admin/offices/${officeId}/update`, payload);
}

export function nominateLeader(nomineeUserId: number, reason: string): Promise<{ ok: boolean }> {
  return authorizedPost<{ ok: boolean }>("/api/v1/leadership/nominations", {
    nominee_user_id: nomineeUserId,
    reason,
  });
}

export function deleteOffice(officeId: number): Promise<Office> {
  return authorizedPost<Office>(`/api/v1/admin/offices/${officeId}/delete`);
}

export function searchAssignableUsers(query: string): Promise<UserListItem[]> {
  return authorizedGet<UserListItem[]>(
    `/api/v1/admin/offices/assignable-users?query=${encodeURIComponent(query)}`,
  );
}

export function assignOffice(officeId: number, userId: number): Promise<Office> {
  return authorizedPost<Office>(`/api/v1/admin/offices/${officeId}/assign`, { user_id: userId });
}

export function removeOfficeAssignment(assignmentId: number): Promise<Office> {
  return authorizedPost<Office>(`/api/v1/admin/offices/assignments/${assignmentId}/remove`);
}

export function fetchLeaderOverview(): Promise<LeaderOverview> {
  return authorizedGet<LeaderOverview>("/api/v1/leader/overview");
}

export function createLeaderAssignedTask(payload: {
  assignee_id: number;
  title: string;
  description: string;
  deadline: string;
  points?: number;
}): Promise<LeaderTask> {
  return authorizedPost<LeaderTask>("/api/v1/leader/tasks", payload);
}

export function fetchLeaderOpenTasks(): Promise<LeaderOpenTask[]> {
  return authorizedGet<LeaderOpenTask[]>("/api/v1/leader/open-tasks");
}

export function createLeaderOpenTask(payload: OpenTaskCreatePayload): Promise<LeaderOpenTask> {
  return authorizedPost<LeaderOpenTask>("/api/v1/leader/open-tasks", payload);
}

export function decideLeaderApplication(
  taskId: number,
  userId: number,
  action: "accept" | "reject",
): Promise<LeaderOpenTask> {
  return authorizedPost<LeaderOpenTask>(
    `/api/v1/leader/open-tasks/${taskId}/applications/${userId}/decide`,
    { action },
  );
}

export function retryTaskDelivery(taskId: number, deliveryId: number): Promise<LeaderOpenTask> {
  return authorizedPost<LeaderOpenTask>(
    `/api/v1/leader/open-tasks/${taskId}/deliveries/${deliveryId}/retry`,
  );
}

export function fetchLeaderActivities(): Promise<ActivitySubmission[]> {
  return authorizedGet<ActivitySubmission[]>("/api/v1/leader/activities");
}

export function decideLeaderActivity(
  submissionId: number,
  action: "approve" | "reject",
): Promise<ActivitySubmission> {
  return authorizedPost<ActivitySubmission>(`/api/v1/leader/activities/${submissionId}/decide`, { action });
}

export function fetchProfile(): Promise<Profile> {
  return authorizedGet<Profile>("/api/v1/profile");
}

export async function downloadResumePdf(): Promise<Blob> {
  if (!sessionToken) {
    throw new ApiError(401, "missing_token");
  }
  const response = await fetch(`${API_BASE_URL}/api/v1/profile/resume.pdf`, {
    headers: { Authorization: `Bearer ${sessionToken}` },
  });
  if (!response.ok) {
    throw new ApiError(response.status, await parseErrorDetail(response));
  }
  return response.blob();
}

export async function downloadEventCalendar(eventId: number): Promise<Blob> {
  if (!sessionToken) throw new ApiError(401, "missing_token");
  const response = await fetch(`${API_BASE_URL}/api/v1/events/${eventId}/calendar.ics`, {
    headers: { Authorization: `Bearer ${sessionToken}` },
  });
  if (!response.ok) throw new ApiError(response.status, await parseErrorDetail(response));
  return response.blob();
}

/** Authenticated poster bytes — required for CANCELLED history (public /event-posters 404). */
export async function downloadEventPoster(eventId: number): Promise<Blob> {
  if (!sessionToken) throw new ApiError(401, "missing_token");
  const response = await fetch(`${API_BASE_URL}/api/v1/events/${eventId}/poster`, {
    cache: "no-store",
    headers: { Authorization: `Bearer ${sessionToken}` },
  });
  if (!response.ok) throw new ApiError(response.status, await parseErrorDetail(response));
  return response.blob();
}

/** iPhone Telegram fallback: send private .ics to the same user's bot chat. */
export function sendEventCalendarToChat(eventId: number): Promise<{ sent: boolean }> {
  return authorizedPost<{ sent: boolean }>(`/api/v1/events/${eventId}/calendar/send`);
}

// Self-service data rights — see app/services/data_rights_service.py and
// docs/DATA_INVENTORY.md section 4.
export async function downloadDataExport(): Promise<Blob> {
  if (!sessionToken) {
    throw new ApiError(401, "missing_token");
  }
  const response = await fetch(`${API_BASE_URL}/api/v1/profile/export`, {
    headers: { Authorization: `Bearer ${sessionToken}` },
  });
  if (!response.ok) {
    throw new ApiError(response.status, await parseErrorDetail(response));
  }
  return response.blob();
}

export function requestAccountDeletion(note?: string): Promise<DeletionRequest> {
  return authorizedPost<DeletionRequest>("/api/v1/profile/delete-request", { note: note ?? null });
}

// Admin review queue for those same requests.
export function fetchDeletionRequests(): Promise<AdminDeletionRequest[]> {
  return authorizedGet<AdminDeletionRequest[]>("/api/v1/admin/data-deletion-requests");
}

export function fulfillDeletionRequest(
  requestId: number,
  approve: boolean,
): Promise<AdminDeletionRequest> {
  return authorizedPost<AdminDeletionRequest>(
    `/api/v1/admin/data-deletion-requests/${requestId}/fulfill`,
    { approve },
  );
}

export function hasSession(): boolean {
  return sessionToken !== null;
}

export function clearSession(): void {
  sessionToken = null;
}

export type PulseCycle = {id:number;week_number:number;date_from:string;date_to:string;status:string;eligible_count:number;submitted_count:number;deadline_at:string;archive_id:number|null};
export type PulseSchedule = {enabled:boolean;open_weekday:number;open_time:string;deadline_hours:number;first_reminder_hours:number;final_reminder_hours:number;report_weekday:number;timezone:string};
export const fetchPulseCycles = () => authorizedGet<PulseCycle[]>("/api/v1/admin/leadership/weekly-pulse/cycles");
export const fetchPulseSchedule = () => authorizedGet<PulseSchedule>("/api/v1/admin/leadership/weekly-pulse/schedule");
export const fetchPulseArchive = (id:number) => authorizedGet<{snapshot:Record<string,unknown>}>(`/api/v1/admin/leadership/weekly-pulse/archives/${id}`);
export async function pulseWrite(path:string, method:string, payload?:unknown):Promise<void> {
  const response=await fetch(`${API_BASE_URL}/api/v1/admin/leadership/weekly-pulse/${path}`,{method,headers:{Authorization:`Bearer ${sessionToken}`,"Content-Type":"application/json"},body:payload===undefined?undefined:JSON.stringify(payload)});
  if(!response.ok)throw new ApiError(response.status,await parseErrorDetail(response));
}
export async function downloadPulseArchive(id:number,format:"docx"|"pdf"):Promise<Blob> {
  const response=await fetch(`${API_BASE_URL}/api/v1/admin/leadership/weekly-pulse/archives/${id}/document?format=${format}`,{headers:{Authorization:`Bearer ${sessionToken}`}});
  if(!response.ok)throw new ApiError(response.status,await parseErrorDetail(response));
  return response.blob();
}
export type PulseQuestion = {key:string;text:string;required:boolean;audience?:string;is_active?:boolean;choices?:string[];condition_key?:string|null;condition_value?:string|null};
export const fetchPulseQuestions = () => authorizedGet<PulseQuestion[]>("/api/v1/admin/leadership/weekly-pulse/questions");

export type WorkTaskTeamMember = {
  user_id: number;
  name: string;
  status: string;
  joined_at: string | null;
  is_responsible: boolean;
  is_proposed_responsible: boolean;
};
export type WorkTaskMaterial = {
  id: string;
  user_id: number;
  user_name: string;
  text: string;
  link: string | null;
  file_id: string | null;
  created_at: string;
};
export type WorkTaskReminderPlan = {
  kind: string;
  recipient_role: string;
  recipient_id: number | null;
  recipient_name?: string;
  scheduled_at: string;
  channel: string;
};
export type WorkTask = {
  id: number;
  title: string;
  description: string;
  assignee_id: number | null;
  assignee_name: string;
  creator_id: number;
  deadline: string | null;
  status: string;
  priority: string;
  project_id: number | null;
  event_id?: number | null;
  blocker: string | null;
  telegram_url: string | null;
  delivery_status: string | null;
  delivery_error?: string | null;
  working_topic_url?: string | null;
  working_topic_closed?: boolean;
  proposed_responsible_id?: number | null;
  responsible_confirmed?: boolean | null;
  team?: WorkTaskTeamMember[];
  team_count?: number;
  materials?: WorkTaskMaterial[];
  next_reminder?: WorkTaskReminderPlan | null;
  submitted_at?: string | null;
  last_return_comment?: string | null;
  submissions: { id: number; text: string; has_file: boolean; status: string; comment: string | null; created_at?: string | null }[];
  history: { action: string; at: string }[];
};
export const fetchWorkTasks=()=>authorizedGet<WorkTask[]>("/api/v1/workcenter/tasks");
export const fetchWorkRoster=()=>authorizedGet<{id:number;name:string}[]>("/api/v1/workcenter/roster");
export const fetchWorkDecisions=()=>authorizedGet<{id:number;text:string;status:string;owner_id:number|null;responsible_id:number|null;task_id:number|null}[]>("/api/v1/workcenter/decisions");
export const fetchWorkAnnouncements=()=>authorizedGet<{id:number;text:string;status:string;kind:string;recipients:number;read:number}[]>("/api/v1/workcenter/announcements");
export async function workWrite(path:string,payload:unknown){
 const response=await fetch(`${API_BASE_URL}/api/v1/workcenter/${path}`,{method:"POST",headers:{Authorization:`Bearer ${sessionToken}`,"Content-Type":"application/json"},body:JSON.stringify(payload)});
 if(!response.ok)throw new ApiError(response.status,await parseErrorDetail(response));
 return response.json();
}
export function deleteWorkDecision(itemId:number,reason=""){
 return authorizedSend<{id:number;status:string;deleted:boolean;reversible:boolean}>("DELETE",`/api/v1/workcenter/decisions/${itemId}`,reason.trim()?{reason:reason.trim()}:{});
}
export function restoreWorkDecision(itemId:number){
 return authorizedPost<{id:number;status:string;restored:boolean}>(`/api/v1/workcenter/decisions/${itemId}/restore`);
}

export const fetchBookAnalytics=()=>authorizedGet<{subscribers:number;responses:number;respondents:number}>("/api/v1/workcenter/book-club/analytics");

export type WorkScope={kind:string;id:number;name:string};
export type WorkScopes={tasks:WorkScope[];broadcasts:WorkScope[];executive:boolean};
export type WorkPerson={id:number;name:string;role:string;offices:string[];can_set_leader:boolean};
export type WorkCampaign={id:number;text:string;status:string;kind:string;mode:string;recipients:number;sent:number;read:number;uncertain:number;unreachable:number};
export const fetchWorkScopes=()=>authorizedGet<WorkScopes>('/api/v1/workcenter/scopes');
export const fetchWorkTeam=(q='',page=0,candidates=false)=>authorizedGet<{items:WorkPerson[];has_more:boolean}>(`/api/v1/workcenter/team?q=${encodeURIComponent(q)}&page=${page}&candidates=${candidates}`);
export const fetchWorkCampaigns=()=>authorizedGet<WorkCampaign[]>('/api/v1/workcenter/campaigns');

export { authorizedGet, authorizedSend };

export async function authorizedBlob(path: string): Promise<Blob> {
  if (!sessionToken) throw new ApiError(401, "missing_token");
  if (!path.startsWith("/api/v1/")) throw new ApiError(400, "invalid_path");
  const response = await fetch(API_BASE_URL + path, {
    cache: "no-store", headers: { Authorization: "Bearer " + sessionToken },
  });
  if (!response.ok) throw new ApiError(response.status, await parseErrorDetail(response));
  return response.blob();
}
