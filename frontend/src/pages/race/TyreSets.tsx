import { useState } from "react";
import { ask, useAnswer, type TyreSetRow } from "../../calls";
import { MISSING, number, percent, signedSeconds } from "../../format";
import { Shown } from "../../parts/Shown";
import { setGroups } from "./words";

export function TyreSets({ uid }: { uid: string }) {
  const answer = useAnswer(ask.tyreSets(uid));
  return (
    <>
      <h2 style={{ margin: "24px 0 6px" }}>Your tyre sets at the end</h2>
      <Shown answer={answer}>
        {({ items }) =>
          items.length ? <Sets items={items} /> : <p className="m">No tyre sets were recorded for this drive.</p>
        }
      </Shown>
    </>
  );
}

function Sets({ items }: { items: TyreSetRow[] }) {
  const [all, setAll] = useState(false);
  return (
    <>
      <table className="tight">
        <thead>
          <tr>
            <th>Tyre</th>
            <th className="n">Sets</th>
            <th className="n">Still available</th>
            <th className="n">Most worn</th>
          </tr>
        </thead>
        <tbody>
          {setGroups(items).map((group) => (
            <tr key={group.tyre}>
              <td>{group.tyre}</td>
              <td className="n r">{group.sets}</td>
              <td className="n r">{group.available}</td>
              <td className="n r">{percent(group.mostWorn, 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <button type="button" className="s" style={{ marginTop: 8 }} aria-expanded={all} onClick={() => setAll(!all)}>
        {all ? "Hide the sets" : "Every set"}
      </button>
      {all && (
        <>
          <table className="tight s" style={{ marginTop: 8 }}>
            <thead>
              <tr>
                <th className="n">Set</th>
                <th>Tyre</th>
                <th className="n">Wear</th>
                <th>Available</th>
                <th className="n">Lap difference</th>
                <th className="n">Laps left</th>
                <th className="n">Usable life</th>
              </tr>
            </thead>
            <tbody>
              {[...items]
                .sort((a, b) => a.set_index - b.set_index)
                .map((set) => (
                  <tr key={set.set_index}>
                    <td className="n r">{set.set_index}</td>
                    <td>
                      {set.visual_compound}
                      {set.actual_compound && set.actual_compound !== set.visual_compound && (
                        <span className="m"> {set.actual_compound}</span>
                      )}
                      {set.fitted && <strong> fitted</strong>}
                    </td>
                    <td className="n r">{percent(set.wear_pct, 0)}</td>
                    <td>{set.available ? "Yes" : "No"}</td>
                    <td className="n r">
                      {set.lap_delta_ms === null ? MISSING : `${signedSeconds(set.lap_delta_ms)} s`}
                    </td>
                    <td className="n r">{number(set.life_span)}</td>
                    <td className="n r">{number(set.usable_life)}</td>
                  </tr>
                ))}
            </tbody>
          </table>
          <p className="m s" style={{ marginTop: 8 }}>
            Lap difference is the game's own estimate against the fitted set. Minus is faster.
          </p>
        </>
      )}
    </>
  );
}
