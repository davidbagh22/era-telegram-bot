export type YearGoal = {
  id: number; owner: string; area: string; lead: string | null; title: string; unit: string;
  start: number; target: number; value: number; count: number; draft: boolean; synced: boolean; mine: boolean;
  can_edit: boolean; score: number; expected: number; month: number; forecast: number | null;
  state: "done" | "late" | "ahead" | "ok";
};
export type IndexPart = { key: string; label: string; weight: number; value: number | null; fact: string | null; about: string };
export type YearBoard = {
  year: number; index: { value: number | null; week: number | null; parts: IndexPart[] };
  goals: YearGoal[]; can_confirm: boolean;
  missing: { owner: string; area: string; mine: boolean }[];
  owners: { owner: string; area: string }[];
};
export type GoalHistory = {
  points: { day: string; value: number }[];
  people: { name: string; amount: number }[];
  entries: { id: number; amount: number; note: string; day: string; who: string | null; can_remove: boolean }[];
};
export type GoalForm = { owner: string; title: string; unit: string; start: number; target: number };
