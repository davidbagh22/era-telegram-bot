import { authorizedBlob, authorizedGet, authorizedSend } from "../../api/client";
import type { Assessment, Dashboard, Extension, Person, Preview, ReviewQueue, Schedule } from "../../types/recruitment2027";

const base = "/api/v1/recruitment-2027";
const post = (path: string, payload: unknown) =>
  authorizedSend<{ ok: true }>("POST", base + path, payload);

async function download(path: string, name: string) {
  const href = URL.createObjectURL(await authorizedBlob(path));
  const link = document.createElement("a");
  link.href = href;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(href), 30_000);
}

export const recruitment = {
  board: () => authorizedGet<Dashboard>(base),
  queue: () => authorizedGet<ReviewQueue>(base + "/review"),
  people: (q: string) => authorizedGet<Person[]>(base + "/people?q=" + encodeURIComponent(q.trim())),
  submit: (role: string, payload: {
    campaign_id: number;
    answers: string[];
    revision?: number;
    name?: string;
    submit: boolean;
    terms: boolean;
    consent: boolean;
    reserve_consent: boolean;
  }) => authorizedSend<{ ok: true; id: number; number: string; revision: number; status: string }>(
    "PUT", base + "/applications/" + encodeURIComponent(role), payload),
  withdraw: (id: number) => post("/applications/" + id + "/withdraw", {}),
  practice: (id: number, text: string) => post("/applications/" + id + "/practice", { text }),
  recommend: (campaign_id: number, position: string, user_id: number) =>
    post("/recommend", { campaign_id, position, user_id }),
  question: (campaign_id: number, position: string, text: string) =>
    post("/question", { campaign_id, position, text }),
  assess: (id: number, data: Assessment | { recused: true }) =>
    post("/applications/" + id + "/review", data),
  appoint: (id: number) => authorizedSend<{ ok: true; tasks_created: number; department_missing: boolean }>(
    "POST", base + "/applications/" + id + "/appoint", {}),
  preview: (data: Schedule) => authorizedSend<Preview>("POST", base + "/preview", data),
  launch: (data: Schedule, key: string) =>
    post("/launch", { ...data, key, approved: true, confirm: true }),
  extend: (id: number, positions: string[], key?: string) =>
    authorizedSend<Extension>("POST", base + "/campaigns/" + id + "/extend", { positions, key }),
  redeliver: (id: number) => post("/applications/" + id + "/redeliver", { confirm: true }),
  downloadPdf: (id: number) => download(base + "/applications/" + id + "/pdf", "ERA_2027_" + String(id).padStart(3, "0") + ".pdf"),
  cancel: (id: number) => post("/campaigns/" + id + "/cancel", { confirm: true }),
  exportReview: () => download(base + "/review.xlsx", "ERA-selection-2027.xlsx"),
};
