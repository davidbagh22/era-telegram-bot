import { authorizedBlob, authorizedGet, authorizedSend } from "../../api/client";
import type { Assessment, Dashboard, Person, Preview, ReviewQueue, Schedule } from "../../types/recruitment2027";

const base = "/api/v1/recruitment-2027";
const post = (path: string, payload: unknown) =>
  authorizedSend<{ ok: true }>("POST", base + path, payload);

export const recruitment = {
  board: () => authorizedGet<Dashboard>(base),
  queue: () => authorizedGet<ReviewQueue>(base + "/review"),
  people: (q: string) => authorizedGet<Person[]>(base + "/people?q=" + encodeURIComponent(q.trim())),
  submit: (role: string, payload: {
    campaign_id: number;
    answers: string[];
    submit: boolean;
    terms: boolean;
    consent: boolean;
    reserve_consent: boolean;
  }) => authorizedSend<{ ok: true }>("PUT", base + "/applications/" + encodeURIComponent(role), payload),
  withdraw: (id: number) => post("/applications/" + id + "/withdraw", {}),
  practice: (id: number, text: string) => post("/applications/" + id + "/practice", { text }),
  recommend: (campaign_id: number, position: string, user_id: number) =>
    post("/recommend", { campaign_id, position, user_id }),
  question: (campaign_id: number, position: string, text: string) =>
    post("/question", { campaign_id, position, text }),
  assess: (id: number, data: Assessment | { recused: true }) =>
    post("/applications/" + id + "/review", data),
  preview: (data: Schedule) => authorizedSend<Preview>("POST", base + "/preview", data),
  launch: (data: Schedule, key: string) =>
    post("/launch", { ...data, key, approved: true, confirm: true }),
  cancel: (id: number) => post("/campaigns/" + id + "/cancel", { confirm: true }),
  exportReview: async () => {
    const href = URL.createObjectURL(await authorizedBlob(base + "/review.xlsx"));
    const link = document.createElement("a");
    link.href = href;
    link.download = "ERA-selection-2027.xlsx";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(href), 30_000);
  },
};
