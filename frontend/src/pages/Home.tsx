import { useEffect, useMemo } from "react";
import { rememberedGame, rememberGame } from "../address";
import { ask, useAnswer, type Circuit, type Drive, type Game, type ZonesResult } from "../api";
import { commonScale } from "../draw/geometry";
import { Outline } from "../draw/Map";
import { drivesOfGame, gamesOf } from "../drives";
import * as format from "../format";
import type { PageProps } from "../App";
import { Shown } from "../parts/Shown";
import { Toggles } from "../parts/Toggles";
import { gameShown, headlineDrive, zoneToWorkOn } from "./home/pick";
import { Wall } from "./home/Wall";

/** In this order, whichever was driven last: the buttons keep their places. */
const GAMES: readonly Game[] = ["f1_23", "assetto_corsa"];

export function Home({ drives, address, go, setParams }: PageProps) {
  const circuits = useAnswer(ask.circuits());
  // Everything on the page is of one game (feature 012, R5.2).
  const asked = address.params.game ?? rememberedGame();
  const game = gameShown(drives, asked);
  const games = gamesOf(drives);
  const here = useMemo(() => drivesOfGame(drives, game), [drives, game]);
  const drive = headlineDrive(here);
  const zones = useAnswer(drive ? ask.zones(drive.session_uid) : null);
  const circuit = circuits.data?.items.find((c) => c.track_id === drive?.track_id);

  useEffect(() => {
    if (address.params.game) rememberGame(address.params.game);
  }, [address.params.game]);

  return (
    <>
      {games.length > 1 ? (
        <div className="row" style={{ marginBottom: 20 }}>
          <Toggles
            label="Game"
            options={GAMES.map((g) => [g, format.gameName(g)] as const)}
            value={game}
            onChange={(g) => setParams({ game: g })}
          />
        </div>
      ) : null}
      {drive ? (
        <div className="last">
          <Headline drive={drive} zones={zones.data} error={zones.error?.message} />
          <div>{circuit ? <Mini circuit={circuit} /> : null}</div>
          <Actions drive={drive} zones={zones.data} go={go} />
        </div>
      ) : (
        <div className="head">
          <h1>No full lap in {format.gameName(game)} yet. Finish a lap to see where you lose time.</h1>
        </div>
      )}
      <Shown answer={circuits}>
        {(data) => {
          const shown = data.items.filter((c) => (c.game ?? "f1_23") === game);
          return shown.length ? (
            <Wall key={game} game={game} circuits={shown} drives={here} go={go} />
          ) : null;
        }}
      </Shown>
    </>
  );
}

const Mini = ({ circuit }: { circuit: Circuit }) => (
  <Outline
    points={circuit.outline}
    perMetre={commonScale([circuit.outline], 280, 140)}
    width={300}
    height={150}
    line={8}
  />
);

function Headline({
  drive,
  zones,
  error,
}: {
  drive: Drive;
  zones: ZonesResult | null;
  error?: string;
}) {
  const counts = drive.best_lap_ms !== null;
  const zone = zones ? zoneToWorkOn(zones.zones) : null;
  // Without a counting lap, the server compares with the fastest full lap (design 6).
  const best = counts ? drive.best_lap_ms : zones?.reference?.lap_time_ms;

  let note = "";
  if (error) note = error;
  else if (!zones) note = "Loading…";
  else if (!zones.enough_laps)
    note = "With fewer than 3 full laps, it is too early to say where you usually lose time.";
  else if (!zones.zones.length) note = "There are no braking zones for this circuit and car yet.";
  else if (!zone) note = "There is no zone where you usually lose time against this lap.";
  else {
    note = `About ${format.seconds(zone.usual_loss_ms)} s there on a normal lap.`;
    if (zone.typical_lap === null) note += " No other lap counts, so there is none to show.";
  }

  return (
    <div>
      <p className="m">
        {counts ? "Last drive with a counting lap" : "Last drive"}: {format.gameName(drive.game)},{" "}
        {drive.track_name},{" "}
        {format.sessionType(drive.session_type_name).toLowerCase()}, {drive.car_type_name},{" "}
        {format.dayMonth(drive.started_at)}
      </p>
      <h1 className="lead">
        {counts
          ? `Your best is ${format.lapTime(best)}.`
          : `No lap counts yet. Your fastest full lap is ${format.lapTime(best)}.`}
        {zone ? ` Zone ${zone.number} is where you usually lose most.` : null}
      </h1>
      <p className={error ? "error" : "m"}>{note}</p>
    </div>
  );
}

function Actions({
  drive,
  zones,
  go,
}: {
  drive: Drive;
  zones: ZonesResult | null;
  go: PageProps["go"];
}) {
  const zone = zones ? zoneToWorkOn(zones.zones) : null;
  const lap = zone?.typical_lap ?? null;
  return (
    <div className="row stack">
      {zone && lap !== null ? (
        <button
          type="button"
          className="go"
          onClick={() =>
            go({
              page: "lap",
              drive: drive.session_uid,
              lap,
              params: { view: "zones", zone: zone.number, against: "best" },
            })
          }
        >
          See zone {zone.number}, lap {lap}
        </button>
      ) : null}
      <button type="button" onClick={() => go({ page: "drive", drive: drive.session_uid })}>
        Drive summary
      </button>
    </div>
  );
}
