import type { FlamePalette } from "../motion/flame";

/** «Огонёк» grows with the community role: hotter, bigger, another colour. */
export const FLAME_STAGES: { role: string; colour: string; palette: FlamePalette }[] = [
  { role: "Участник", colour: "красное", palette: ["#E3173E", "#FF6A1F", "#FFC85A"] },
  { role: "Активист", colour: "золотое", palette: ["#F08A00", "#FFB81F", "#FFEFA0"] },
  { role: "Лидер", colour: "бирюзовое", palette: ["#00917F", "#19D3B0", "#B5FFE6"] },
  { role: "Руководитель", colour: "синее", palette: ["#1747F0", "#2F9BFF", "#B4E6FF"] },
  { role: "Совет", colour: "фиолетовое", palette: ["#7A1FE0", "#B65CFF", "#EFC9FF"] },
  { role: "Админ", colour: "белое", palette: ["#8E8BD8", "#DAD9FF", "#FFFFFF"] },
];

const ROLE_ORDER = ["participant", "activist", "leader", "head", "council", "admin"];

export function flameStage(user: { role: string; is_admin: boolean; is_leader: boolean }): number {
  if (user.is_admin) return ROLE_ORDER.length - 1;
  return Math.max(0, ROLE_ORDER.indexOf(user.role), user.is_leader ? 2 : 0);
}
