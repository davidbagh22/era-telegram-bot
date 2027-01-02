export type SpaceAction = "accept" | "decline" | "done" | "approve" | "return" | "ask_move" | "move" | "move_yes"
  | "move_no" | "assign" | "cancel" | "team_add" | "team_remove"
  | "comment" | "remind" | "daily";

export interface SpaceUnit {
  key: string; title: string; mine: boolean; lead: string | null;
  seats: string[];
}

export interface SpaceLeader {
  id: number; name: string; me: boolean; posts: string[]; area: string; units: string[]; rights: string[]; can_give: boolean;
  open: number; late: number; review: number;
}

export interface SpaceTask {
  id: number; title: string; text: string; unit: string | null; kind: "task" | "request"; personal: boolean; position: boolean;
  /** Created here: it has actions and a conversation. Older department tasks are answered in «Задания». */
  native: boolean;
  who: string | null; who_id: number | null; author: string | null; for_me: boolean; from_me: boolean;
  due: string | null; late: boolean; open: boolean; status: string; answer: string | null; points: number; places: number | null; team: { id: number; name: string | null }[]; project: number | null;
  move: { to: string; why: string } | null;
  /** Reminded every day from the start; the last «напомнить сейчас»; messages inside the task. */
  daily: boolean; pinged: string | null; replies: number;
  actions: SpaceAction[];
}

export interface SpaceNote { at: string; kind: SpaceAction; text: string; who: string | null; me: boolean;
  file: { key: string; name: string; image: boolean } | null }

export interface SpacePart { unit: string; what: string; deadline: string }

export interface SpaceProject {
  id: number; title: string; text: string; author: string | null; day: string | null; time: string | null;
  place: string | null; costs: string | null; parts: SpacePart[]; launched: boolean;
  can_launch: boolean; can_edit: boolean; can_close: boolean;
}

export interface Space {
  leaders: SpaceLeader[]; vacant: { unit: string | null; title: string }[];
  units: SpaceUnit[]; tasks: SpaceTask[]; projects: SpaceProject[];
  can: { project: boolean; personal: boolean; };
}

export interface PartnerContact {
  id: number; name: string; position: string | null; phone: string | null; telegram: string | null; email: string | null;
  note: string | null; can_remove: boolean;
}

export interface PartnerCard {
  id: number; name: string; description: string; url: string | null;
  /** Only leaders see the notes and the contacts. */
  notes: string | null; contacts: PartnerContact[];
  /** Members see the name, description and link of a public card. */
  public: boolean;
  /** Issues ERA certificates: the name and description are fixed. */
  issuer: boolean;
  can_rename: boolean; can_remove: boolean;
}

export interface PartnerBoard { partners: PartnerCard[]; can: { publish: boolean } }
