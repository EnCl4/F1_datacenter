/**
 * The coach (step B2, R8): the corners that cost the most time on the last lap, and what was
 * different in the first one. Facts and differences only, no advice (R8.10).
 */
import { useLive } from "../common";
import {
  bestCornerLabel,
  coachSentence,
  coachTitle,
  comparedLines,
  cornerLabel,
  cornerSentences,
  firstSentence,
  lossWords,
  NO_DIFFERENCE,
} from "./words";

export function Work() {
  const coach = useLive((s) => s.ac.coach);
  const race = useLive((s) => s.ac.race);
  const said = coachSentence(coach, race);
  const [first, ...others] = coach?.why_none ? [] : (coach?.lost ?? []);
  const best = coach?.why_none ? null : (coach?.best ?? null);
  const sentences = first ? cornerSentences(first) : [];
  return (
    <section className="pan ac-work">
      <div className="l">{coachTitle(race)}</div>
      {first ? (
        <>
          <h2 className="corner">
            {cornerLabel(first)} <span className="lo">{lossWords(first)}</span>
          </h2>
          <div className="what">
            {(sentences.length ? sentences : [NO_DIFFERENCE]).map((text) => (
              <p key={text}>{text}</p>
            ))}
          </div>
        </>
      ) : (
        <p className="said">{said}</p>
      )}
      {others.map((corner) => (
        <div key={corner.zone} className="other">
          <span>{cornerLabel(corner)}</span>
          <b className="lo">{lossWords(corner)}</b>
        </div>
      ))}
      {best ? (
        <div className="other">
          <span>{bestCornerLabel(best)}</span>
          <b className="ga">{lossWords(best)}</b>
        </div>
      ) : null}
      <div className="ac-bottom">
        {comparedLines(coach).map((text) => (
          <p key={text} className="m">
            {text}
          </p>
        ))}
      </div>
    </section>
  );
}

/** While driving: the first corner, for a few seconds after the line (R8.4). Its place stays. */
export function Flash() {
  const corner = useLive((s) => s.corner);
  return (
    <section className={corner ? "pan flash on" : "pan flash"} role="status">
      {corner ? (
        <>
          <div className="l">Last lap</div>
          <div className="x" title={cornerLabel(corner)}>
            {cornerLabel(corner)}
          </div>
          <div className="x lo">{lossWords(corner)}</div>
          <div className="say">{firstSentence(corner)}</div>
        </>
      ) : null}
    </section>
  );
}
