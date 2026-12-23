export type RecruitmentView = "jobs" | "mine" | "selection" | "campaign";

export interface RoleCard {
  title: string;
  meta: string;
  quote: string | null;
  intro: string | null;
  note: string | null;
  goals_title: string;
  goals: string[];
  work: string | null;
  conditions: string;
  approvals: string;
  no_guarantee: string;
  practice: string;
}

export interface Vacancy {
  key: string;
  title: string;
  hours: string;
  practice: string;
  goals: string[];
  limits: string;
  terms: string;
  vacant: boolean;
  card: RoleCard;
  section: string;
  deputy_of: string | null;
}

export interface MenuItem {
  label: string;
  positions: string[];
}

export type Buttons = { text: string; url?: string; callback_data?: string }[][];

export interface Schedule {
  opens: string;
  closes: string;
  positions: string[];
}

export interface Campaign extends Schedule {
  id: number;
  review_until: string;
  status: "scheduled" | "open" | "review" | "closed" | "cancelled";
}

export interface Preview {
  key: string;
  group: string;
  personal: string;
  group_buttons: Buttons;
  personal_buttons: Buttons;
  recipients: number;
  unavailable: number;
  chat: string;
  can_launch: boolean;
}

export type Decision = "interview" | "recommended" | "reserve" | "rejected" | "approved";
export interface Assessment {
  status: Decision;
  interview_at?: string;
  scores?: number[];
  practice_marks?: number[];
  notes?: string;
  feedback?: string;
}

export interface Application {
  id: number;
  number: string;
  campaign_id: number;
  revision: number;
  applicant_name: string | null;
  position: string;
  name: string;
  user_id: number;
  answers: string[];
  reserve_consent: boolean;
  status: Decision | "draft" | "submitted" | "appointed" | "withdrawn";
  practice: string;
  practice_due: string | null;
  feedback: string;
  interview_at: string | null;
  submitted_at: string | null;
}

export interface Candidate extends Application {
  scores: number[];
  total: number | null;
  notes: string;
  recommendations: number;
  achievements: string[];
  completed: number;
  late: number;
  recused: boolean;
  band: string | null;
  document: { status: DocumentStatus; label: string; error: string | null } | null;
}

export type DocumentStatus = "queued" | "sending" | "sent" | "failed" | "uncertain" | "setup";

export interface Extension {
  key: string;
  positions: string[];
  added: string[];
  group: string;
  personal: string;
  group_buttons: Buttons;
  personal_buttons: Buttons;
  queued: number;
}

export interface Dashboard {
  chair: boolean;
  reviewer: boolean;
  now: string;
  campaign: Campaign | null;
  roles: Vacancy[];
  questions: string[];
  mine: Application[];
  delivery_enabled: boolean;
  menu: MenuItem[];
  answer_limit: number;
  me: { name: string; username: string | null };
}

export interface ReviewQueue {
  items: Candidate[];
  delivery: Record<string, number>;
  documents: { counts: Record<string, number>; reasons: Record<string, number>; enabled: boolean; recipient_ready: boolean } | null;
}

export interface Person {
  id: number;
  name: string;
}
