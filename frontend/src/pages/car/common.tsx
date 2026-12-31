/** What the views of the Car page that follow laps share: the choice of a lap. */
import type { LapCarRow, LapRow } from "../../api";
import { LapChart } from "../../draw/LapChart";
import * as format from "../../format";

export interface CarLaps {
  /** Every row of `/car`, also of an unfinished lap. */
  rows: readonly LapCarRow[];
  /** The laps of the charts: those with a lap time, or every row if none has one. */
  shown: readonly LapCarRow[];
  numbers: readonly number[];
  lapOf: ReadonlyMap<number, LapRow>;
  /** The chosen lap, one of `numbers`. */
  lap: number;
  /** The drive's best lap, else its fastest one. */
  usual: number;
  /** `null` when no lap counts. */
  best: number | null;
  choose: (lap: number) => void;
}

export function carLaps(
  rows: readonly LapCarRow[],
  laps: readonly LapRow[],
  best: number | null,
  wanted: number | null,
  choose: (lap: number) => void,
): CarLaps {
  const lapOf = new Map(laps.map((l) => [l.lap_number, l]));
  const timed = rows.filter((r) => lapOf.get(r.lap_number)?.lap_time_ms);
  const shown = timed.length ? timed : rows;
  const numbers = shown.map((r) => r.lap_number);
  const time = (n: number) => lapOf.get(n)?.lap_time_ms ?? Infinity;
  const usual =
    best !== null && numbers.includes(best)
      ? best
      : numbers.reduce((a, b) => (time(b) < time(a) ? b : a), numbers[numbers.length - 1]);
  const lap = wanted !== null && numbers.includes(wanted) ? wanted : usual;
  return { rows, shown, numbers, lapOf, lap, usual, best, choose };
}

/** The chosen lap, with the laps before and after it. */
export function LapBar({ data }: { data: CarLaps }) {
  const { numbers, lapOf, lap, usual, best, choose } = data;
  const at = numbers.indexOf(lap);
  const chosen = lapOf.get(lap);
  const about = [
    chosen?.lap_time_ms ? format.lapTime(chosen.lap_time_ms) : "no lap time",
    lap === best ? "your best lap" : lap === usual && best === null && chosen?.lap_time_ms ? "your fastest lap" : "",
    best === null ? "no lap of this drive counts" : "",
    chosen && !chosen.counts && best !== null
      ? format.exclusion(chosen.exclusion_reason, chosen.off_track_ms)
      : "",
  ];
  return (
    <div className="row car-lapbar">
      <button type="button" className="s" aria-label="Previous lap" disabled={at <= 0} onClick={() => choose(numbers[at - 1])}>
        ←
      </button>
      <span className="big r">Lap {lap}</span>
      <button
        type="button"
        className="s"
        aria-label="Next lap"
        disabled={at >= numbers.length - 1}
        onClick={() => choose(numbers[at + 1])}
      >
        →
      </button>
      <span className="m">{about.filter(Boolean).join(", ")}</span>
      {lap !== usual && (
        <button type="button" className="s" onClick={() => choose(usual)}>
          {best === null ? "Fastest lap" : "Best lap"}
        </button>
      )}
    </div>
  );
}

/** A slower lap than this share of the best one sits at the edge, or it would flatten the rest. */
const SLOW = 1.12;

/** The lap times under a chart, on the same laps (R8.2). */
export function LapTimes({ data, height = 120, nameRoom }: { data: CarLaps; height?: number; nameRoom?: boolean }) {
  const { numbers, lapOf, lap, usual, best, choose } = data;
  const times = numbers.map((n) => lapOf.get(n)?.lap_time_ms ?? null);
  const limit = (lapOf.get(usual)?.lap_time_ms ?? Infinity) * SLOW;
  const slow = times.some((t) => t !== null && t > limit);
  // The axis names two real laps: the fastest, and the slowest that isn't held at the edge.
  const drawn = times.filter((t): t is number => t !== null && t <= limit);
  if (times.every((t) => t === null)) return <p className="m">No lap of this drive has a lap time.</p>;
  return (
    <>
      <LapChart
        title="Lap time"
        value={format.lapTime(lapOf.get(lap)?.lap_time_ms)}
        laps={numbers}
        lines={[{ name: "Lap time", values: times, colour: "var(--line)" }]}
        kind="points"
        invert
        max={slow ? limit : undefined}
        ticks={drawn.length ? [Math.min(...drawn), Math.max(...drawn)] : undefined}
        format={format.lapTime}
        height={height}
        lap={lap}
        onLap={choose}
        lapNumbers
        nameRoom={nameRoom}
        hollow={numbers.map((n) => lapOf.get(n)?.counts === false)}
        best={best}
      />
      <p className="m s">
        Higher is faster. Click a lap to choose it. Hollow laps don't count.
        {slow ? " Very slow laps are held at the bottom edge." : ""}
      </p>
    </>
  );
}
