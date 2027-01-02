export interface Community {
  as_of: string;
  can_open: boolean;
  totals: { projects: number; initiatives: number; members: number; leaders: number } | null;
}
export type Assessment = { score: number; status: string; ratings: Record<string, number> };
export type PersonalTask = { id: number; title: string; due: string | null; report_result?: boolean };
export type Hints = { timing: number | null; reports: number | null; goals: number | null };
export type LeaderRow = {
  id: number; name: string; roles: string[]; hints: Hints; overdue: number; due: number; on_time: number;
  reports: number; weeks: number; goal_done: number; goal_total: number; score: number | null; status: string | null;
};
export type TeamMember = {
  id: number; name: string; position: string; title: string;
  tasks: Record<"week" | "review" | "late", PersonalTask[]>;
  report: { start: string; result: string | null; next: string[]; help: string | null } | null;
  stats: LeaderRow;
};
/** Common goals above the leaders' task feed. */
export interface GoalsSummary {
  progress: number; until: string;
  goals: Board["goals"];
  mine: Board["positions"];
}
export interface Board {
  as_of: string;
  roles: string[];
  progress: number;
  indicators: { key: string; label: string; value: number; minimum: number }[];
  goals: { key: string; label: string; value: number | null; minimum: number; target: number; unit: string }[];
  cohort: { size: number; first: number; second: number; led: number } | null;
  tasks: Record<"month" | "week" | "review" | "late" | "completed", PersonalTask[]>;
  positions: { key: string; title: string; goals: string[] }[];
  calendar: { date: string; title: string }[];
  projects: string[];
  portfolio: string[];
  reports: { start: string; title: string | null }[];
  weights: { key: string; label: string; weight: number }[];
  assessment: Assessment | null;
  can_review: boolean;
  can_record: boolean;
  minutes?: { id: number; ref: string; date: string; final: boolean; task: number | null;
    data: { meeting: string; participants: string; author: string; circulated: string; speaker: string;
      proposal: string; materials: string; votes: number[]; late: boolean } }[];
  executors?: { id: number; name: string }[];
  weekly?: { name: string; result: string | null; next: string[]; help: string | null }[];
  departments?: Department[];
  routes: { id: number; department: string; chat: string; topic: number; revision: string }[];
  appointments?: { id: number; label: string }[];
  links?: Record<string, number>;
  delivery_available?: boolean;
  picker_bot?: string;
  reviewees: { id: number; name: string; roles: string[] }[];
  leaders?: LeaderRow[];
  team?: TeamMember[];
  annual?: { key: string; title: string; target: number; fact: number | null }[];
}

export type Department = {
  id: number;
  name: string;
  chat: { name: string; id: string; topic: number; revision: string; enabled: boolean } | null;
};
