import { useEffect, useMemo } from "react";
import { ask, useAnswer, type Drive, type LapKey, type TrackLapRow } from "../../api";
import * as format from "../../format";
import { Shown } from "../../parts/Shown";
import { lapsByDrive, sameLap } from "./choices";

interface Props {
  drive: Drive;
  drives: readonly Drive[];
  chosen: LapKey;
  reference: LapKey | null;
  onChoose: (lap: LapKey) => void;
  onClose: () => void;
}

/** Every lap at this circuit to choose as the reference, by drive (R5.11). */
export function CompareWith(props: Props) {
  const answer = useAnswer(ask.lapsAtTrack(props.drive.track_id));
  const { onClose } = props;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (document.querySelector("dialog[open]")) return;
      onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <section className="lap-compare" aria-label="Compare with a lap at this circuit">
      <Shown answer={answer}>{({ items }) => <Drives {...props} laps={items} />}</Shown>
    </section>
  );
}

function Drives({ drive, drives, chosen, reference, onChoose, laps }: Props & { laps: TrackLapRow[] }) {
  const groups = useMemo(() => lapsByDrive(laps, drive.session_uid), [laps, drive.session_uid]);
  const best = useMemo(() => new Map(drives.map((d) => [d.session_uid, d.best_lap_number])), [drives]);
  if (!groups.length) return <p className="m">No finished lap at this circuit yet.</p>;
  return (
    <div className="plist">
      {groups.map((group) => {
        const { session_uid, started_at, session_type_name, car_type_name } = group[0];
        const quick = group.find((lap) => lap.lap_number === best.get(session_uid));
        const when = `${format.dayLong(started_at)}, ${format.clock(started_at)}`;
        const type = format.sessionType(session_type_name);
        const usable = (lap: TrackLapRow) => lap.has_trace && !sameLap(lap, chosen);
        return (
          <div key={session_uid} className="lap-drive">
            <span>
              <b>{session_uid === drive.session_uid ? "This drive" : when}</b>
              <br />
              <span className="m s">
                {type} · {car_type_name}
              </span>
            </span>
            {quick ? (
              <button
                type="button"
                className="s"
                aria-pressed={sameLap(quick, reference)}
                disabled={!usable(quick)}
                aria-label={`Compare with the best lap of ${type}, ${when}: ${format.lapTime(quick.lap_time_ms)}`}
                onClick={() => onChoose(quick)}
              >
                Best lap {format.lapTime(quick.lap_time_ms)}
              </button>
            ) : (
              <span className="m s">No lap counts</span>
            )}
            <select
              className="s"
              aria-label={`Another lap of ${type}, ${when}`}
              value={reference?.session_uid === session_uid ? reference.lap_number : ""}
              onChange={(event) => onChoose({ session_uid, lap_number: Number(event.target.value) })}
            >
              <option value="" disabled>
                Choose a lap
              </option>
              {group.map((lap) => (
                <option key={lap.lap_number} value={lap.lap_number} disabled={lap.lap_time_ms === null || !usable(lap)}>
                  {lapText(lap, lap === quick, sameLap(lap, chosen))}
                </option>
              ))}
            </select>
          </div>
        );
      })}
    </div>
  );
}

function lapText(lap: TrackLapRow, best: boolean, chosen: boolean): string {
  if (lap.lap_time_ms === null) return `Lap ${lap.lap_number}, not finished`;
  const notes = [
    best ? "best" : "",
    lap.counts ? "" : `does not count: ${format.exclusion(lap.exclusion_reason, lap.off_track_ms).toLowerCase()}`,
    lap.has_trace ? "" : "no charts",
    chosen ? "the lap you are looking at" : "",
  ].filter(Boolean);
  return `Lap ${lap.lap_number}, ${format.lapTime(lap.lap_time_ms)}${notes.length ? ` (${notes.join("; ")})` : ""}`;
}
