import { ApiError, authenticate } from "./client";
import { getInitData } from "../telegram/webApp";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";
let tokenPromise: Promise<string> | null = null;

export interface PostEventCertificateCandidate {
  user_id: number;
  name: string;
  status: string;
  eligible: boolean;
  selectable: boolean;
  attended: boolean;
  no_show: boolean;
  certificate_id: number | null;
  certificate_status: string | null;
  selected: boolean;
}

export interface PostEventCertificateReview {
  event_id: number;
  event_title: string;
  event_date: string;
  ready: boolean;
  reason: string | null;
  state: string | null;
  rev: number;
  selected_count: number;
  candidates: PostEventCertificateCandidate[];
  helper: string;
}

export interface PostEventCertificateConfirmResult {
  issued: string[];
  already: string[];
  skipped: string[];
}

export interface PostEventCertificateDelivery {
  sent: number;
  pending: number;
  skipped: number;
  not_queued: number;
  attention: string[];
}

function devTelegramId(): number | undefined {
  const raw = new URLSearchParams(window.location.search).get("devTelegramId");
  if (!raw) return undefined;
  const parsed = Number(raw);
  return Number.isFinite(parsed) ? parsed : undefined;
}

async function token(): Promise<string> {
  if (!tokenPromise) {
    tokenPromise = authenticate(getInitData(), devTelegramId())
      .then((result) => result.token)
      .catch((error) => {
        tokenPromise = null;
        throw error;
      });
  }
  return tokenPromise;
}

async function parseError(response: Response): Promise<never> {
  let detail = response.statusText;
  try {
    detail = ((await response.json()) as { detail?: string }).detail ?? detail;
  } catch {
    // Keep client errors opaque.
  }
  throw new ApiError(response.status, detail);
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const sessionToken = await token();
  const body = init?.body;
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${sessionToken}`,
      ...(body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) return parseError(response);
  return (await response.json()) as T;
}

export function fetchPostEventCertificates(eventId: number): Promise<PostEventCertificateReview> {
  return requestJson<PostEventCertificateReview>(`/api/v1/admin/events/${eventId}/post-event-certificates`);
}

export function changePostEventCertificateSelection(
  eventId: number,
  mode: "toggle" | "all" | "none" | "attended",
  userId?: number,
): Promise<PostEventCertificateReview> {
  return requestJson<PostEventCertificateReview>(
    `/api/v1/admin/events/${eventId}/post-event-certificates/selection`,
    {
      method: "POST",
      body: JSON.stringify({ mode, user_id: userId ?? null }),
    },
  );
}

export function confirmPostEventCertificates(
  eventId: number,
  rev: number,
): Promise<PostEventCertificateConfirmResult> {
  return requestJson<PostEventCertificateConfirmResult>(
    `/api/v1/admin/events/${eventId}/post-event-certificates/confirm`,
    {
      method: "POST",
      body: JSON.stringify({ rev }),
    },
  );
}

export function fetchPostEventCertificateDelivery(eventId: number): Promise<PostEventCertificateDelivery> {
  return requestJson<PostEventCertificateDelivery>(
    `/api/v1/admin/events/${eventId}/post-event-certificates/delivery`,
  );
}
