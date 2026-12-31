import { ask, useAnswer, type Drive, type LapRow, type ZonesResult } from "../api";
import * as format from "../format";
import { LapChart } from "../draw/LapChart";
import type { PageProps } from "../App";
import { DriveConditions } from "../parts/Conditions";
import { Head, Stat } from "../parts/Head";
import { Marks } from "../parts/Marks";
import { Shown } from "../parts/Shown";
import { AllLaps } from "./drive/Laps";
import { lapTimes } from "./drive/summary";
import { NextTime, ZoneRanking } from "./drive/Zones";

function title(drive: Drive, zones: ZonesResult | null): string {
  if (zones?.best_zones_joined_ms != null) {
    return `Your best zones joined: ${format.lapTime(zones.best_zones_joined_ms)}.`;
  }
  if (drive.best_lap_ms !== null) return `Your best lap: ${format.lapTime(drive.best_lap_ms)}.`;
  return drive.num_full_laps ? "No lap counts in this drive." : "No full lap in this drive.";
}

/** The note under "Best zones joined": always says that it is an estimate (R4.2). */
function joinedNote(zones: ZonesResult): string {
  const gain = zones.best_zones_gain_ms;
  if (gain !== null) {
    return gain ? `${format.seconds(gain)} s faster, estimated` : "An estimate: your best lap has every best zone";
  }
  if (!zones.enough_laps) return "Too few laps";
  return zones.zones.length ? "No lap counts" : "No braking zones";
}

/** Every full lap, faster higher; the ones that don't count are hollow (R4.3). */
function YourLaps({
  rows,
  drive,
  onLap,
}: {
  rows: readonly LapRow[];
  drive: Drive;
  onLap: (lap: number) => void;
}) {
  const { full, fastest, slowest, cut } = lapTimes(rows);
  return (
    <section className="rule">
      <h2>Your laps</h2>
      {!full.length ? (
        <p className="m">No lap was finished, so there are no lap times to show.</p>
      ) : (
        <>
          <p className="m s">
            Higher is faster. Hollow laps do not count. Pick one to compare it.
            {cut ? ` Laps over ${format.lapTime(slowest)} sit at the bottom.` : null}
          </p>
          <LapChart
            title="Lap times"
            hideTitle
            kind="points"
            laps={full.map((r) => r.lap_number)}
            lines={[{ values: full.map((r) => r.lap_time_ms), colour: "transparent" }]}
            hollow={full.map((r) => !r.counts)}
            best={drive.best_lap_number}
            min={fastest}
            max={slowest}
            invert
            lapNumbers
            format={format.lapTime}
            onLap={onLap}
          />
        </>
      )}
    </section>
  );
}

export function AfterDrive({ drive, address, go, setParams, askDelete }: PageProps) {
  const uid = drive.session_uid;
  const detail = useAnswer(ask.drive(uid));
  const laps = useAnswer(ask.laps(uid));
  const stints = useAnswer(ask.stints(uid));
  const zones = useAnswer(ask.zones(uid));
  const race = drive.session_category === "race";
  const allLaps = address.params.show === "laps";
  const onLap = (lap: number) => go({ page: "lap", lap });

  return (
    <>
      <Head
        title={title(drive, zones.data)}
        sub={
          <>
            <DriveConditions drive={drive} />{" "}
            <Marks drive={drive} parts={detail.data?.recording_parts} />
          </>
        }
      >
        {race ? (
          <button type="button" onClick={() => go({ page: "race" })}>
            See the race
          </button>
        ) : null}
        <button type="button" onClick={() => askDelete(drive)}>
          Delete this drive
        </button>
      </Head>

      <div className="two half">
        <div>
          <Shown answer={zones}>
            {(z) => (
              <div className="stats">
                <Stat
                  label="Best lap"
                  value={format.lapTime(drive.best_lap_ms)}
                  note={
                    <>
                      {drive.best_lap_number === null
                        ? "No lap counts"
                        : `Lap ${drive.best_lap_number}`}
                      <br />
                      {format.sessionType(drive.session_type_name)}, {drive.car_type_name}
                    </>
                  }
                />
                <Stat
                  label="Best zones joined"
                  value={format.lapTime(z.best_zones_joined_ms)}
                  note={joinedNote(z)}
                />
                <Stat label="Drive" value={format.minutes(drive.duration_s)} />
                <Stat
                  label="Laps that count"
                  value={`${drive.num_counting_laps} of ${drive.num_full_laps}`}
                  note="full laps"
                />
              </div>
            )}
          </Shown>
          <Shown answer={laps}>
            {({ items }) => <YourLaps rows={items} drive={drive} onLap={onLap} />}
          </Shown>
          {/* Without a counting lap, only pit or safety car laps may be left to compare. */}
          {zones.data && drive.num_counting_laps ? <NextTime zones={zones.data} go={go} /> : null}
        </div>
        {/* Loading and a failure are said once, at the left. */}
        {zones.data ? (
          <ZoneRanking
            zones={zones.data}
            counting={drive.num_counting_laps > 0}
            assettoCorsa={format.isAssettoCorsa(drive.game)}
            go={go}
          />
        ) : null}
      </div>

      <section className="rule">
        <button
          type="button"
          aria-expanded={allLaps}
          onClick={() => setParams({ show: allLaps ? null : "laps" })}
        >
          {allLaps ? "Hide all laps" : "All laps"}
        </button>
        {allLaps ? (
          <div style={{ marginTop: 16 }}>
            <Shown answer={laps}>
              {({ items }) => (
                <AllLaps
                  laps={items}
                  stints={stints.data?.items ?? []}
                  race={race}
                  assettoCorsa={format.isAssettoCorsa(drive.game)}
                  onLap={onLap}
                />
              )}
            </Shown>
          </div>
        ) : null}
      </section>
    </>
  );
}
