import { useRef } from "react";
import { useMotionPreference } from "../motion/MotionPreference";
import { useOrbit3d } from "../orbit3d/useOrbit3d";
import { selectionHaptic } from "../telegram/webApp";
import { OpportunitiesIcon, EventIcon, IdeaIcon, ProjectsIcon } from "./icons";

export type OrbitNodeKey = "vector" | "events" | "ideas" | "teams";

const NODES: { key: OrbitNodeKey; label: string; hint: string; className: string }[] = [
  { key: "vector", label: "Мой вектор", hint: "Психологические тесты", className: "era-orbit-node--people" },
  { key: "events", label: "События", hint: "Афиша", className: "era-orbit-node--events" },
  { key: "ideas", label: "Идеи", hint: "Предложить", className: "era-orbit-node--ideas" },
  { key: "teams", label: "Команды", hint: "Проекты", className: "era-orbit-node--teams" },
];

interface OrbitNavigatorProps {
  onSelect: (node: OrbitNodeKey) => void;
}

/** Interactive home orbit: centre ЭРА + four nodes. Real 3D where the GPU allows
 * it (src/orbit3d); the CSS orbit below is the fallback and keeps the same buttons. */
export function OrbitNavigator({ onSelect }: OrbitNavigatorProps) {
  const { motionAllowed } = useMotionPreference();
  const rootRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const live3d = useOrbit3d(rootRef, canvasRef, motionAllowed);

  return (
    <div
      ref={rootRef}
      className="era-orbit-navigator"
      data-3d={live3d ? "true" : undefined}
      role="navigation"
      aria-label="Твоя орбита"
      data-paused={motionAllowed ? "false" : "true"}
    >
      <canvas ref={canvasRef} className="era-orbit-canvas" aria-hidden="true" />
      <svg className="era-orbit-connections" viewBox="0 0 100 100" fill="none" aria-hidden="true">
        <defs><linearGradient id="orbit-light"><stop style={{ stopColor: "var(--era-cyan)" }} stopOpacity=".15" /><stop offset=".5" style={{ stopColor: "var(--era-cyan)" }} /><stop offset="1" style={{ stopColor: "var(--era-primary)" }} stopOpacity=".25" /></linearGradient></defs>
        <circle cx="50" cy="50" r="37" />
        <path d="M23 23Q50 28 50 50Q50 28 77 23M23 77Q50 72 50 50Q50 72 77 77" />
      </svg>
      <div className="era-orbit-navigator__ring" aria-hidden="true" />
      <div className="era-orbit-navigator__center" aria-hidden="true">
        ЭРА
      </div>
      {NODES.map((node) => (
        <button
          key={node.key}
          type="button"
          className={`era-orbit-node ${node.className}`}
          data-paused={motionAllowed ? "false" : "true"}
          aria-label={`${node.label}: ${node.hint}`}
          onClick={() => {
            selectionHaptic();
            onSelect(node.key);
          }}
        >
          <span className="era-orbit-node__shell" aria-hidden="true" />
          <span className="era-orbit-node__content">
            <span className="era-orbit-node__icon" aria-hidden="true">
              {node.key === "vector" ? <OpportunitiesIcon /> : node.key === "events" ? <EventIcon /> : node.key === "ideas" ? <IdeaIcon /> : <ProjectsIcon />}
            </span>
            <span className="era-orbit-node__label">{node.label}</span>
            <span className="era-orbit-node__hint">{node.hint}</span>
          </span>
        </button>
      ))}
    </div>
  );
}
