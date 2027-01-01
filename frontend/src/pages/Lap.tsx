import { useEffect, useMemo, useRef, useState } from "react";
import { replaceAddress } from "../address";
import { ask, useAnswer, type LapKey, type LapRow } from "../api";
import * as format from "../format";
import type { PageProps } from "../App";
import { Head } from "../parts/Head";
import { Switch } from "../parts/Toggles";
import { defaultLap, nameOf, NO_POINT, onTrack, referenceOf, sameLap } from "./lap/choices";
import { CompareWith } from "./lap/CompareWith";
import { Drawn } from "./lap/Drawn";
import { useLapView } from "./lap/load";

/** One lap, compared with another or alone: the whole lap, its braking zones, or a replay. */
export function Lap({ drive, drives, address, go, setParams }: PageProps) {
  const uid = drive.session_uid;
  const lapList = useAnswer(ask.laps(uid));
  // Its reference is the drive's best lap, or its fastest one when no lap counts.
  const own = useAnswer(ask.zones(uid));
  const known = lapList.data && own.data ? { laps: lapList.data.items, zones: own.data } : null;
  const traced = useMemo(() => new Set(own.data?.laps.map((l) => l.lap_number)), [own.data]);
  const best: LapKey | null = own.data?.reference ?? null;

  const { params } = address;
  const exists = !!known?.laps.some((l) => l.lap_number === address.lap);
  const number = !known
    ? null
    : exists
      ? address.lap
      : defaultLap(known.laps, traced, best?.lap_number ?? null);
  const chosen = useMemo<LapKey | null>(
    () => (number === null ? null : { session_uid: uid, lap_number: number }),
    [uid, number],
  );
  // A lap that this drive doesn't have leaves the address.
  const wrong = !!known && address.lap !== null && !exists;
  useEffect(() => {
    if (wrong) replaceAddress({ ...address, lap: null });
  }, [wrong, address]);

  /** What the switch turns on again. */
  const last = useRef<string>();
  if (params.against !== "none") last.current = params.against;
  const wanted = referenceOf(last.current, best);
  const reference = params.against === "none" || sameLap(wanted, chosen) ? null : wanted;
  const row = known?.laps.find((l) => l.lap_number === number);
  const { view: shown, error, loading } = useLapView(row?.has_trace ? chosen : null, reference, best);

  const bestAlone = sameLap(chosen, best) && !reference;
  /** Where "My best lap" goes back to. */
  const before = useRef<{ lap: number; against: string | null } | null>(null);
  const showBest = () => {
    if (!best || !known) return;
    if (!bestAlone) {
      before.current = { lap: number!, against: params.against ?? null };
      go({ lap: best.lap_number, params: { against: null } });
      return;
    }
    const back = before.current ?? { lap: defaultLap(known.laps, traced, best.lap_number)!, against: null };
    go({ lap: back.lap, params: { against: back.against } });
  };

  const [choosing, setChoosing] = useState(false);
  const chooser = useRef<HTMLButtonElement>(null);
  const closeChooser = () => {
    setChoosing(false);
    chooser.current?.focus();
  };

  if (!known || !chosen || !row) {
    const failed = lapList.error ?? own.error;
    if (failed) return <p className="error" role="alert">{failed.message}</p>;
    if (known) return <p className="m">This drive has no laps.</p>;
    return <p className="m" role="status">Loading…</p>;
  }

  const wantedName = wanted && nameOf(wanted, best, drive, drives);
  return (
    <>
      <div className="row lap-choice">
        <select
          aria-label="Lap"
          value={chosen.lap_number}
          onChange={(event) => go({ lap: Number(event.target.value) })}
        >
          {known.laps.map((lap) => (
            <option
              key={lap.lap_number}
              value={lap.lap_number}
              disabled={!lap.has_trace}
            >
              {lapText(lap, best, drive.best_lap_number !== null)}
            </option>
          ))}
        </select>
        {best ? (
          <button type="button" aria-pressed={bestAlone} onClick={showBest}>
            {drive.best_lap_number === null ? "My fastest lap" : "My best lap"}
          </button>
        ) : null}
        {wanted && wantedName ? (
          <Switch
            checked={reference !== null}
            disabled={sameLap(wanted, chosen)}
            onChange={(on) => setParams({ against: on ? (last.current ?? null) : "none" })}
          >
            Compare with {wantedName.long.replace(/^your /, "")}
          </Switch>
        ) : null}
        <button
          ref={chooser}
          type="button"
          aria-expanded={choosing}
          onClick={() => setChoosing(!choosing)}
        >
          {choosing ? "Close" : "Compare with…"}
        </button>
      </div>
      {choosing ? (
        <CompareWith
          drive={drive}
          drives={drives}
          chosen={chosen}
          reference={reference}
          onChoose={(lap) => {
            const own = sameLap(lap, best);
            setParams({ against: own ? null : `${lap.session_uid}:${lap.lap_number}` });
            closeChooser();
          }}
          onClose={closeChooser}
        />
      ) : null}
      {!row.has_trace ? (
        <Head title={`Lap ${row.lap_number}`}>
          <p className="m">
            {row.lap_time_ms === null ? "This lap was not finished and has no charts." : "This lap has no charts."}
          </p>
        </Head>
      ) : error ? (
        <>
          <Head title={`Lap ${chosen.lap_number}`} />
          <p className="error" role="alert">{error.message}</p>
        </>
      ) : !shown ? (
        <p className="m" role="status">Loading…</p>
      ) : !onTrack(shown.lap) ? (
        <Head title={`Lap ${shown.lap.lap_number}`} sub={NO_POINT} />
      ) : (
        <div aria-busy={loading}>
          <Drawn
            shown={shown}
            laps={known.laps}
            drive={drive}
            drives={drives}
            best={best}
            params={params}
            setParams={setParams}
          />
        </div>
      )}
    </>
  );
}

function lapText(lap: LapRow, best: LapKey | null, counted: boolean): string {
  const charts = lap.has_trace ? "" : "no charts";
  if (lap.lap_time_ms === null) return `Lap ${lap.lap_number}, not finished${charts && ` (${charts})`}`;
  const notes = [
    lap.lap_number === best?.lap_number ? (counted ? "best" : "fastest") : "",
    lap.counts ? "" : "does not count",
    charts,
  ].filter(Boolean);
  const note = notes.length ? ` (${notes.join(", ")})` : "";
  return `Lap ${lap.lap_number}, ${format.lapTime(lap.lap_time_ms)}${note}`;
}
