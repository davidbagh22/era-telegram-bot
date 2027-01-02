import type { CSSProperties } from "react";
import { EventObject } from "./EventObject";

const COLOURS = ["var(--era-primary)", "#ffffff", "#6c63ff", "#b9b7e0"];
const PIECES = Array.from({ length: 22 }, (_, i) => {
  const angle = (i / 22) * Math.PI * 2;
  const reach = 90 + ((i * 37) % 60);
  return {
    "--x": `${Math.round(Math.cos(angle) * reach)}px`,
    "--y": `${Math.round(Math.sin(angle) * reach * 0.62 - 26)}px`,
    "--r": `${(i * 97) % 540}deg`,
    background: COLOURS[i % COLOURS.length],
    animationDelay: `${120 + (i % 5) * 22}ms`,
  } as CSSProperties;
});

/** One burst when a place is booked: the event's object makes a full turn. */
export function Celebration({ title }: { title: string }) {
  return (
    <div className="era-celebration" aria-hidden="true">
      {PIECES.map((style, i) => <i key={i} style={style} />)}
      <EventObject title={title} />
    </div>
  );
}
