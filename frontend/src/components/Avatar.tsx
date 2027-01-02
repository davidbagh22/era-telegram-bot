import { Mascot } from "./Mascot";

const SIZES = { sm: 32, md: 48 } as const;

interface AvatarProps {
  firstName: string;
  lastName?: string | null;
  size?: keyof typeof SIZES;
}

/** ERA doesn't have a profile-photo pipeline into the Mini App API (the
 * Bot's own admin-facing photo review is a separate, Bot-only surface —
 * see docs/BOT_VS_MINIAPP_AUDIT.md) — so the avatar was always going to be
 * a placeholder, not an <img>. This is a deliberate, permanent choice, not
 * a "photo support coming later" placeholder.
 *
 * It's «Огонёк», the ERA mascot, not initials — this component is only ever used to show
 * "you" (Home's own hero, Profile's own header; grep before assuming
 * otherwise if you're tempted to reuse it for a roster/list of *other*
 * people, where initials would actually earn their keep by telling people
 * apart). A flame doesn't need to distinguish you from anyone else, and it
 * reuses the bot's own "🔥 Открыть ЭРА" mark instead of yet another
 * generic initials-in-a-circle avatar. */
export function Avatar({ firstName, lastName, size = "md" }: AvatarProps) {
  const px = SIZES[size];
  const name = [firstName, lastName].filter(Boolean).join(" ").trim() || "участник ЭРА";
  return (
    <div
      style={{
        width: px,
        height: px,
        borderRadius: "50%",
        background: "#fff",
        boxShadow: `0 0 0 1px rgba(255,255,255,0.5) inset, 0 ${px * 0.12}px ${px * 0.32}px rgba(var(--era-accent-rgb), 0.35)`,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        flexShrink: 0,
      }}
      role="img"
      aria-label={`Аватар: ${name}`}
    >
      <Mascot size={px * 0.82} />
    </div>
  );
}
