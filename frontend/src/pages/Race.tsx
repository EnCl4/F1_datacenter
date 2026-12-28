import { ask, useAnswer, type Drive, type RaceResult } from "../calls";
import { newestWithFullLap } from "../drives";
import type { PageProps } from "../NewApp";
import { Head } from "../parts/Head";
import { Shown } from "../parts/Shown";
import { Toggles } from "../parts/Toggles";
import { AllCars, Standings } from "./race/Cars";
import { Events } from "./race/Events";
import { RaceChart, type Show } from "./race/RaceChart";
import { TyreSets } from "./race/TyreSets";
import { headline, paceWords, tyreWords } from "./race/words";

const SHOWS: [Show, string][] = [
  ["positions", "Positions"],
  ["gap", "Gap to you"],
  ["pace", "Lap times"],
];

export function Race(props: PageProps) {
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
