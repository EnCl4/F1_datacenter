import { Fragment, useState } from "react";
import type { Circuit, Drive, Game } from "../../api";
import { commonScale } from "../../draw/geometry";
import { Outline } from "../../draw/Map";
import * as format from "../../format";
import type { PageProps } from "../../App";
import { fastestBest } from "./pick";
import { Progress } from "./Progress";

/* The box of one circuit on the wall. It shrinks with its column, and all shrink alike. */
const WIDTH = 240;
const HEIGHT = 166;

export function Wall({
  game,
  circuits,
  drives,
  go,
}: {
  /** All of these circuits and drives are of this game. */
  game: Game;
  circuits: Circuit[];
  drives: readonly Drive[];
  go: PageProps["go"];
}) {
  const [open, setOpen] = useState<number | null>(null);
  const scale = commonScale(
    circuits.map((c) => c.outline),
    WIDTH - 14,
    HEIGHT - 16,
  );
  return (
    <>
      <div className="head wallhead">
        <h2>Your circuits in {format.gameName(game)}</h2>
        <p className="m s">All at the same scale. A thicker line means more drives.</p>
      </div>
      <div className="wall wallflow">
        {circuits.map((c) => {
          const best = fastestBest(c.best);
          const on = open === c.track_id;
          return (
            <Fragment key={c.track_id}>
              <button
                type="button"
                aria-pressed={on}
                aria-expanded={on}
                onClick={() => setOpen(on ? null : c.track_id)}
              >
                <Outline
                  points={c.outline}
                  perMetre={scale}
                  width={WIDTH}
                  height={HEIGHT}
                  line={Math.min(Math.max(2 + c.drives * 0.55, 3), 10)}
                  colour={on ? "var(--ink)" : undefined}
                />
                <h2>{c.track_name}</h2>
                <div className="r big">{best ? format.lapTime(best.lap_time_ms) : format.MISSING}</div>
                <div className="s">
                  {best
                    ? `${format.sessionType(best.session_type_name)} · ${best.car_type_name}`
                    : "No lap counts yet"}
                </div>
                <div className="m s">
                  {format.plural(c.drives, "drive")}, last {format.dayShort(c.last_at)}
                </div>
              </button>
              {on ? <Opened circuit={c} drives={drives} go={go} /> : null}
            </Fragment>
          );
        })}
      </div>
    </>
  );
}

/** One circuit: its best lap, the best lap of each drive over time, and its drives. */
function Opened({
  circuit,
  drives,
  go,
}: {
  circuit: Circuit;
  drives: readonly Drive[];
  go: PageProps["go"];
}) {
  const best = fastestBest(circuit.best);
  const here = drives.filter((d) => d.track_id === circuit.track_id && d.num_full_laps > 0);
  const openDrive = (uid: string) => go({ page: "drive", drive: uid });
  const bestDrive = here.find((d) => d.session_uid === best?.session_uid);
  const sameCar = format.isAssettoCorsa(circuit.game) ? "the same car" : "the same type of car";
  // Named only when they differ, so that two lines of the chart can be told apart.
  const assists = new Set(here.map((d) => d.assists_summary)).size > 1;

  return (
    <section className="open" aria-label={circuit.track_name}>
      <div>
        <Outline
          points={circuit.outline}
          perMetre={commonScale([circuit.outline], 300, 250)}
          width={320}
          height={270}
          line={9}
          colour="var(--ink)"
        />
      </div>
      <div>
        <h2>
          {circuit.track_name}, {format.number(circuit.length_m / 1000, 3)} km
        </h2>
        <p className="m">
          {best && bestDrive ? (
            <>
              Best lap {format.lapTime(best.lap_time_ms)},{" "}
              {format.sessionType(best.session_type_name).toLowerCase()}, {best.car_type_name},{" "}
              {format.dayShort(bestDrive.started_at)}.{" "}
            </>
          ) : null}
          Lines join only drives of the same type, with the same driving assists and {sameCar}.
          Other drives stand alone.
        </p>
        <Progress drives={drives} trackId={circuit.track_id} onOpen={openDrive} />
        <p className="m s">Open a drive:</p>
        <div className="row">
          {here.map((d) => (
            <button
              key={d.session_uid}
              type="button"
              className="s"
              onClick={() => openDrive(d.session_uid)}
            >
              {format.dayShort(d.started_at)} · {format.sessionType(d.session_type_name)} ·{" "}
              {d.car_type_name} ·{" "}
              {d.best_lap_ms === null ? "no counting lap" : format.lapTime(d.best_lap_ms)}
              {assists ? ` · ${d.assists_summary}` : ""}
              {d.session_uid === best?.session_uid ? <b> · best</b> : null}
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}
