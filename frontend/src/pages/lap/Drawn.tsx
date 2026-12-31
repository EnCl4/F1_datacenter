import { memo, useMemo } from "react";
import type { Params, ParamChanges } from "../../address";
import type { Drive, LapKey, LapRow, LapTrace } from "../../api";
import { cursor } from "../../draw/cursor";
import { Replay } from "../../draw/Replay";
import * as format from "../../format";
import { Conditions } from "../../parts/Conditions";
import { Head } from "../../parts/Head";
import { Toggles } from "../../parts/Toggles";
import {
  byLoss,
  closeUp,
  direction,
  nameOf,
  partOf,
  sameLap,
  viewOf,
  zoneRows,
  type Name,
  type View,
  type ZoneRow,
} from "./choices";
import type { LapView } from "./load";
import { WholeLap } from "./WholeLap";
import { Zones } from "./Zones";

const VIEWS: readonly (readonly [View, string])[] = [
  ["map", "Whole lap"],
  ["zones", "Braking zones"],
  ["replay", "Replay"],
];

/** What the three views are given. */
export interface ViewProps {
  shown: LapView;
  rows: ZoneRow[];
  /** Of the reference, or `null` for a lap alone. */
  name: Name | null;
  onZone: (number: number) => void;
}

interface DrawnProps {
  shown: LapView;
  /** Every lap of the drive: only they say how long a lap was off the track. */
  laps: readonly LapRow[];
  drive: Drive;
  drives: readonly Drive[];
  best: LapKey | null;
  params: Params;
  setParams: (changes: ParamChanges) => void;
}

/** Everything that is about the numbers of the shown laps. */
export const Drawn = memo(function Drawn({ shown, laps, drive, drives, best, params, setParams }: DrawnProps) {
  const { lap, reference, zones, context } = shown;
  const rows = useMemo(() => zoneRows(zones, lap.lap_number), [zones, lap]);
  const name = reference && nameOf(reference, best, drive, drives);
  const isBest = sameLap(lap, best);
  const view = viewOf(params);

  const end = lastMetre(lap, reference);
  const range = useMemo(() => partOf(params, end), [params, end]);

  const openZone = (number: number) => {
    setParams({ view: "zones", zone: number });
    window.scrollTo(0, 0);
  };
  const asked = Number(params.zone);
  const zone =
    rows.find((row) => row.number === asked) ?? (reference ? byLoss(rows) : rows)[0] ?? null;

  /** Why a lap doesn't count, in a sentence. A lap of another drive has no time off the track. */
  const why = (of: LapTrace) => {
    const row = of.session_uid === drive.session_uid ? laps.find((l) => l.lap_number === of.lap_number) : null;
    return format.exclusion(of.exclusion_reason, row?.off_track_ms).toLowerCase();
  };

  const notes = [
    lap.lap_time_ms !== null && !lap.counts ? `This lap does not count: ${why(lap)}.` : "",
    drive.best_lap_number === null && best && (isBest || sameLap(reference, best))
      ? `No lap of this drive counts, so your fastest lap, lap ${best.lap_number}, takes the place of the best one.`
      : reference && !reference.counts
        ? `The reference does not count: ${why(reference)}.`
        : "",
  ].filter(Boolean);

  const props: ViewProps = { shown, rows, name, onZone: openZone };
  return (
    <>
      <Head title={<Title {...props} best={isBest} counted={drive.best_lap_number !== null} />}>
        <Toggles
          label="View"
          options={VIEWS}
          value={view}
          onChange={(to) => setParams({ view: to === "map" ? null : to })}
        />
      </Head>
      {context || notes.length ? (
        <div className="m lap-conditions">
          {context ? <p><Conditions context={context} /></p> : null}
          {notes.length ? <p>{notes.join(" ")}</p> : null}
        </div>
      ) : null}
      {view === "map" ? (
        <WholeLap {...props} range={range} last={end} setParams={setParams} />
      ) : view === "zones" ? (
        <Zones
          {...props}
          zone={zone}
          onWatch={() => {
            // The replay plays the selected part, so the zone becomes that part.
            const [from, to] = closeUp(zone!);
            cursor.set(from);
            setParams({ view: "replay", from, to });
          }}
        />
      ) : (
        <Replay
          lap={lap}
          reference={reference}
          zones={zones.zones}
          range={range}
          names={{ lap: `lap ${lap.lap_number}`, reference: name?.long ?? "" }}
          brakes={{
            lap: rows.map((row) => row.mine?.brake_start_m ?? null),
            reference: reference ? zones.reference_zones.map((zone) => zone.brake_start_m) : [],
          }}
        />
      )}
    </>
  );
});

/** Metres to the end of the lap. Traces often lack the last one or two, so the circuit helps. */
function lastMetre(lap: LapTrace, reference: LapTrace | null): number {
  const ends = [lap, reference].map((trace) => trace?.channels.distance_m.at(-1) ?? 0);
  return Math.round(Math.max(lap.track_length_m, ...ends));
}

/** The result in one sentence: the total, and the zone with the largest loss (R5.1). */
function Title({ shown, rows, name, best, counted }: ViewProps & { best: boolean; counted: boolean }) {
  const { lap, reference } = shown;
  if (lap.lap_time_ms === null) {
    return (
      <>
        Lap {lap.lap_number} <span className="m">was not finished, so it has no lap time.</span>
      </>
    );
  }
  if (!reference || !name) {
    const what = best ? `Your ${counted ? "best" : "fastest"} lap of this drive.` : `Lap ${lap.lap_number} on its own.`;
    return (
      <>
        {format.lapTime(lap.lap_time_ms)}. <span className="m">{what}</span>
      </>
    );
  }
  const worst = byLoss(rows)[0];
  const loss = worst?.mine?.loss_ms;
  const total = reference.lap_time_ms === null ? null : lap.lap_time_ms - reference.lap_time_ms;
  return (
    <>
      {format.signedSeconds(total)} s.{" "}
      <span className="m">
        {loss == null
          ? `Against ${name.long}.`
          : direction(loss) === 1
            ? `Biggest loss: zone ${worst.number}, ${format.zoneDiff(loss)}.`
            : "No braking zone lost time."}
      </span>
    </>
  );
}
