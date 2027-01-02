import { Mascot } from "./Mascot";
import { useMotionPreference } from "../motion/MotionPreference";

interface TestOrbitProps {
  tests: { code: string; done: boolean }[];
  /** The test that was finished just now: its planet flies onto the orbit. */
  landed?: string | null;
  /** Role step of the mascot. */
  stage?: number;
}

/** One planet per core test. Finished tests light up; the orbit turns slowly. */
export function TestOrbit({ tests, landed = null, stage = 0 }: TestOrbitProps) {
  const { motionAllowed, liveBackground } = useMotionPreference();
  const done = tests.filter((item) => item.done).length;
  return (
    <div className="era-test-orbit" data-paused={!motionAllowed || !liveBackground} data-complete={tests.length > 0 && done === tests.length} role="img" aria-label={`Пройдено тестов: ${done} из ${tests.length}`}>
      <div className="era-test-orbit__ring">
        {tests.map((item, index) => (
          <span key={item.code} className="era-test-orbit__slot" style={{ transform: `rotate(${(index * 360) / tests.length}deg) translateY(-43px)` }}>
            <span className="era-test-orbit__planet" data-done={item.done} data-landed={item.code === landed} />
          </span>
        ))}
      </div>
      {landed ? <Mascot round size={58} stage={stage} joy={1} /> : <strong className="era-test-orbit__core">{done}<small>/{tests.length}</small></strong>}
    </div>
  );
}
