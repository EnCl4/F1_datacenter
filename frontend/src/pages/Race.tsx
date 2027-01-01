import { ask, useAnswer, type Drive, type LapRow, type RaceResult } from "../api";
import { newestWithFullLap } from "../drives";
import * as format from "../format";
import type { PageProps } from "../App";
import { Head } from "../parts/Head";
import { Shown } from "../parts/Shown";
import { Toggles } from "../parts/Toggles";
import { AllCars, Standings } from "./race/Cars";
import { Events } from "./race/Events";
import { RaceChart, type Show } from "./race/RaceChart";
import { TyreSets } from "./race/TyreSets";
import { headline, OTHERS_NOT_RECORDED, ownHeadline, ownStops, paceWords, tyreWords } from "./race/words";

const SHOWS: [Show, string][] = [
  ["positions", "Positions"],
  ["gap", "Gap to you"],
  ["pace", "Lap times"],
];

export function Race(props: PageProps) {
  const { drive } = props;
  const own = format.isAssettoCorsa(drive.game) && drive.session_category === "race";
  return own ? <OwnRace {...props} /> : <FullRace {...props} />;
}

/** A race of Assetto Corsa: your places, your laps and your pit stops. */
function OwnRace({ drive, go }: PageProps) {
  const answer = useAnswer(ask.laps(drive.session_uid));
  const stints = useAnswer(ask.stints(drive.session_uid));
  return (
    <Shown answer={answer}>
      {({ items }) => {
        const { title, sub } = ownHeadline(drive, items);
        return (
          <>
            <Head title={title} sub={sub} />
            <p style={{ marginBottom: 16 }}>{OTHERS_NOT_RECORDED}</p>
            <OwnLaps laps={items} onLap={(lap) => go({ page: "lap", lap })} />
            <Shown answer={stints}>{(data) => <OwnStops stops={ownStops(items, data.items)} />}</Shown>
          </>
        );
      }}
    </Shown>
  );
}

function OwnStops({ stops }: { stops: readonly { lap: number; text: string }[] }) {
  if (!stops.length) return null;
  return (
    <section className="rule">
      <h2>Pit stops</h2>
      {stops.map((stop) => (
        <p key={stop.lap} style={{ marginTop: 6 }}>
          {stop.text}
        </p>
      ))}
    </section>
  );
}

function OwnLaps({ laps, onLap }: { laps: readonly LapRow[]; onLap: (lap: number) => void }) {
  const done = laps.filter((lap) => lap.lap_time_ms !== null);
  if (!done.length) return null;
  return (
    <table className="tight">
      <thead>
        <tr>
          <th>Lap</th>
          <th className="n">Time</th>
          <th className="n">Place</th>
          <th>Counts</th>
          <th>
            <span className="unseen">Open</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {done.map((lap) => (
          <tr key={lap.lap_number}>
            <td>{lap.lap_number}</td>
            <td className="n">{format.lapTime(lap.lap_time_ms)}</td>
            <td className="n">{lap.car_position ? format.ordinal(lap.car_position) : format.MISSING}</td>
            <td>{lap.counts ? "Yes" : `No: ${format.exclusion(lap.exclusion_reason, lap.off_track_ms)}`}</td>
            <td className="n">
              <button type="button" className="s" aria-label={`Open lap ${lap.lap_number}`} onClick={() => onLap(lap.lap_number)}>
                Open
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function FullRace(props: PageProps) {
  const answer = useAnswer(ask.race(props.drive.session_uid));
  if (answer.error?.code === "not_a_race") {
    return <NotARace message={answer.error.message} {...props} />;
  }
  return <Shown answer={answer}>{(race) => <View race={race} {...props} />}</Shown>;
}

function NotARace({ message, drives, go }: PageProps & { message: string }) {
  const race: Drive | null = newestWithFullLap(drives.filter((d) => d.session_category === "race"));
  return (
    <>
      <p style={{ marginBottom: 12 }}>{message}</p>
      {race && (
        <button type="button" onClick={() => go({ drive: race.session_uid })}>
          Open your newest race
        </button>
      )}
    </>
  );
}

function View({ race, drive, address, go, setParams }: PageProps & { race: RaceResult }) {
  if (!race.laps_recorded) {
    return (
      <>
        <p>No lap of this race was finished, so there are no positions, gaps or lap times to show.</p>
        <div className="two half rule">
          <Events race={race} />
          <div style={{ minWidth: 0 }}>
            <TyreSets uid={drive.session_uid} />
          </div>
        </div>
      </>
    );
  }
  const show = SHOWS.find(([value]) => value === address.params.show)?.[0] ?? "positions";
  // A car without a lap has no line, so it can't be the rival.
  const others = race.cars.filter((car) => !car.is_player && car.lap_ms.length);
  const rival =
    others.find((car) => String(car.car_idx) === address.params.rival) ??
    others.find((car) => car.car_idx === race.start_rival) ??
    others[0];
  const onRival = (carIdx: number) => setParams({ rival: carIdx });
  const { title, sub } = headline(race);

  return (
    <>
      <Head title={title} sub={sub}>
        {rival && <Toggles label="The chart shows" options={SHOWS} value={show} onChange={(v) => setParams({ show: v })} />}
      </Head>
      {!rival ? (
        <p>No other car finished a lap, so there is nothing to compare with.</p>
      ) : (
        <>
          <div className="rc">
            <RaceChart
              race={race}
              rival={rival}
              show={show}
              onRival={onRival}
              onOpenLap={(lap) => go({ page: "lap", lap })}
            />
            <Standings race={race} rival={rival} onRival={onRival} />
          </div>
          <div className="two half rule">
            <Events race={race} />
            <div style={{ minWidth: 0 }}>
              <h2>You and {rival.name}</h2>
              <p style={{ margin: "6px 0 4px", maxWidth: "56ch" }}>{paceWords(rival)}</p>
              <p className="m s">Their tyres: {tyreWords(rival.stints)}.</p>
              <TyreSets uid={drive.session_uid} />
            </div>
          </div>
          <AllCars race={race} />
        </>
      )}
    </>
  );
}
