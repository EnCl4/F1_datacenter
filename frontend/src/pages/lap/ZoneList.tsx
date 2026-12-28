import * as format from "../../format";
import { byLoss, direction, type Name, type ZoneRow } from "./choices";

/** The braking zones as rows to open: by time lost while comparing, else in driving order. */
export function ZoneList({ rows, name, onZone }: { rows: ZoneRow[]; name: Name | null; onZone: (zone: number) => void }) {
  const list = name ? byLoss(rows) : rows;
  const size = (row: ZoneRow) => Math.abs((name ? row.mine?.loss_ms : row.mine?.slowest_kph) ?? 0);
  // Alone, the bars start at 0 and end at the fastest of the slow points.
  const most = Math.max(...list.map(size));
  return (
    <div>
      <div className="crow m s" style={{ border: 0 }}>
        <span />
        <span>{name ? `Time against ${name.long}` : "Slowest speed"}</span>
        <span>{name ? "Seconds" : "km/h"}</span>
        <span>{name ? "Braking varies by" : "Braking from"}</span>
      </div>
      {list.map((row) => {
        const way = name ? direction(row.mine?.loss_ms) : 0;
        const width = `${Math.max(2, (size(row) / most) * 100)}%`;
        return (
          <button key={row.number} type="button" className="crow r" onClick={() => onZone(row.number)}>
            <span className="sign">
              <span className="lap-hidden">Zone </span>
              {row.number}
            </span>
            <span>
              {name ? (
                way !== 0 && <span className={way > 0 ? "bar" : "bar g"} style={{ display: "block", width }} />
              ) : size(row) > 0 ? (
                <span className="lap-speed" style={{ width }} />
              ) : null}
            </span>
            <span>
              {name ? format.zoneDiff(row.mine?.loss_ms, "") : format.number(row.mine?.slowest_kph)}
            </span>
            <span className="m">
              {!name
                ? format.metres(row.mine?.brake_start_m)
                : row.brake_spread_m === null
                  ? format.MISSING
                  : `± ${format.metres(row.brake_spread_m)}`}
            </span>
          </button>
        );
      })}
    </div>
  );
}
