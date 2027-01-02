interface MascotProps {
  size?: number;
  /** "joy" closes the eyes and hops: for a finished test and a tap. */
  mood?: "calm" | "joy";
}

/** «Огонёк», the ERA mascot: the flame people already know from the bot and
 * the profile, now with a face. Its colours stay the same in every theme, so
 * it is always the same character. Movement lives in motion.css. */
export function Mascot({ size = 72, mood = "calm" }: MascotProps) {
  return (
    <svg className="era-mascot" data-mood={mood} width={size} height={size} viewBox="0 0 64 64" fill="none" aria-hidden="true">
      <ellipse className="era-mascot__shadow" cx="32" cy="60.5" rx="13" ry="2.2" fill="#0B0A24" fillOpacity="0.16" />
      <g className="era-mascot__body">
        <path className="era-mascot__flame" d="M33 3c2 8 15 15 17 29 1.7 14-7 26-18 26S12.5 47 14 33c.8-7 4.5-11 7-16 1 4 2.5 6 4.5 7C25 15 28 8 33 3Z" fill="#E3173E" />
        <path className="era-mascot__glow" d="M33 17c1.5 6 11 11 11.5 20.500C45 47 39.5 55 32 55s-13-7-12.3-16c.4-5 3-8 5-11 .8 2.5 2 3.7 3.6 4.300C28 26 30 21 33 17Z" fill="#FFB53C" />
        <ellipse cx="32" cy="45" rx="9.5" ry="8.5" fill="#FFF3D6" />
        <g className="era-mascot__eyes" stroke="#1B1550" strokeWidth="2.4" strokeLinecap="round">
          {mood === "joy"
            ? <path d="M25 41.500q2-3 4 0M35 41.500q2-3 4 0" />
            : <path d="M27 40v2.200M37 40v2.2" strokeWidth="3.6" />}
        </g>
        <path d={mood === "joy" ? "M28.5 46q3.5 5 7 0Z" : "M29 46.500q3 2.6 6 0"} stroke="#1B1550" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" fill={mood === "joy" ? "#E3173E" : "none"} />
        <circle cx="23.6" cy="46" r="1.9" fill="#FF7A6B" fillOpacity="0.7" /><circle cx="40.4" cy="46" r="1.9" fill="#FF7A6B" fillOpacity="0.7" />
      </g>
    </svg>
  );
}
