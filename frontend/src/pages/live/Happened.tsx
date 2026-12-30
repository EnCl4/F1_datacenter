/** What happened, newest first (R3.10). */
import { known } from "../../live/types";
import { useLive, useStore } from "./common";
import { ago, eventText } from "./words";

export function Happened() {
  const log = useLive((s) => s.data.log);
  const laps = useLive((s) => s.data.laps);
  // The ages are counted in whole seconds.
  const second = useLive((s) => (known(s.data.fast?.t) ? Math.floor(s.data.fast.t) : null));
  const state = useStore().data;
  const lines = (log ?? []).flatMap((event) => {
    const text = eventText(event, state, laps ?? []);
    const mine = event.a !== null && (event.a === state.drive?.me || event.b === state.drive?.me);
    return text ? [{ t: event.t, text, mine }] : [];
  });
  return (
    <section className="pan">
      <h2>What happened</h2>
      <div className="happened">
        {lines.length ? (
          lines.slice(0, 14).map((line, i) => (
            <div key={i} className={line.mine ? "mine" : undefined}>
              <span className="m">{ago(second, line.t)}</span>
              <span className="what" title={line.text}>
                {line.text}
              </span>
            </div>
          ))
        ) : (
          <p className="m">Nothing yet.</p>
        )}
      </div>
    </section>
  );
}
