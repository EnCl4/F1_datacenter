import assert from "node:assert/strict";
import test from "node:test";
import type { LapRow, RaceCar, RaceResult } from "../src/api.ts";
import * as words from "../src/pages/race/words.ts";

/** A car and a race made for the test. */
function car(more: Partial<RaceCar> = {}): RaceCar {
  return {
    car_idx: 1,
    name: "Rival",
    is_player: false,
    place: 1,
    best_lap_ms: 80000,
    fastest_of_race: false,
    stints: "",
    out_on_lap: null,
    laps_behind: 0,
    gap_ms: 900,
    lap_ms: [80000, 81000],
    position: [1, 1],
    to_you_ms: [-100, -900],
    usual_pace_ms: -224,
    you_faster_laps: 1,
    laps_compared: 2,
    ...more,
  };
}

const me = (more: Partial<RaceCar> = {}) =>
  car({ car_idx: 0, name: "Me", is_player: true, place: 3, position: [2, 2], gap_ms: 0, ...more });

function race(more: Partial<RaceResult> = {}, mine: Partial<RaceCar> = {}): RaceResult {
  return {
    finished: true,
    laps_recorded: 2,
    total_laps: 2,
    line_position: 2,
    final_position: 3,
    penalties_s: 6,
    pit_laps: [],
    start_rival: 1,
    cars: [car(), me(mine)],
    tyres: [{ from_lap: 1, to_lap: 2, tyre: "Soft" }],
    conditions: [{ from_lap: 1, weather: "light rain", track_temp_c: 28, air_temp_c: 23 }],
    safety_car_laps: [],
    events: [],
    ...more,
  };
}

test("says how penalties changed the result", () => {
  const { title, sub } = words.headline(race());
  assert.equal(title, "You finished 3rd of 2.");
  assert.match(sub, /You crossed the line 2nd; 6 s of penalties made it 3rd\. No pit stop\./);
});

test("a finish without penalties says nothing about the line", () => {
  const { sub } = words.headline(race({ penalties_s: 0, line_position: 3, pit_laps: [14, 44] }));
  assert.doesNotMatch(sub, /crossed|penalt/);
  assert.match(sub, /2 pit stops, after laps 14 and 44\./);
});

test("a retired car", () => {
  const { title, sub } = words.headline(race({ final_position: 20, line_position: 20 }, { out_on_lap: 3 }));
  assert.equal(title, "You retired on lap 3 and were classified 20th of 2.");
  assert.doesNotMatch(sub, /crossed/);
});

test("a race recorded only in part", () => {
  const { title, sub } = words.headline(
    race({ finished: false, final_position: null, line_position: 1, total_laps: 57, penalties_s: 0 }, { place: 1 }),
  );
  assert.equal(title, "You were 1st of 2 after lap 2.");
  assert.match(sub, /The recording ends there; the race has 57 laps\./);
});

test("says where a car is against you in words", () => {
  assert.equal(words.toYou(car({ gap_ms: -9285 }), true), "9.3 s ahead");
  assert.equal(words.toYou(car({ gap_ms: 939 }), true), "0.9 s behind");
  assert.equal(words.toYou(car({ laps_behind: -32, gap_ms: 52000 }), true), "32 laps ahead");
  assert.equal(words.toYou(car({ laps_behind: 1, gap_ms: null }), false), "1 lap behind");
  assert.equal(words.toYou(car({ laps_behind: 0, gap_ms: null }), false), "–");
  assert.equal(words.toYou(car({ laps_behind: null, gap_ms: null }), false), "–");
  assert.equal(words.toYou(car({ out_on_lap: 35, laps_behind: 37 }), true), "Out, lap 35");
});

test("pace: plus means the car is slower than you", () => {
  assert.match(words.paceWords(car({ usual_pace_ms: -224 })), /0\.22 s slower\. You were faster on 1 of 2 laps\./);
  assert.match(words.paceWords(car({ usual_pace_ms: 643 })), /0\.64 s faster/);
  assert.equal(words.paceWords(car({ usual_pace_ms: null })), "There are too few laps to compare your pace.");
});

test("tyres in words", () => {
  assert.equal(words.tyreWords("Soft → Hard (1 stop)"), "Soft → Hard, 1 stop");
  assert.equal(words.tyreWords("Soft (0 stops)"), "Soft, no stop");
  assert.equal(words.tyreWords(""), "not recorded");
});

test("a lap in one sentence, with a car that didn't drive it", () => {
  const r = race({ safety_car_laps: [2] });
  assert.match(words.lapWords(r, car(), 2), /^Lap 2: you 2nd, .*Rival 1st, 1:21\.000, 0\.9 s ahead of you\. Safety car\. Light rain/);
  assert.match(words.lapWords(r, car({ lap_ms: [80000] }), 2), /Rival has no time for this lap\./);
});

test("marked laps that follow each other are one block", () => {
  assert.deepEqual(
    words.markedRuns([2, 3, 4, 9], "Safety car").map((run) => [run.from, run.to]),
    [
      [2, 4],
      [9, 9],
    ],
  );
});

test("events of yours keep the winner", () => {
  const event = { lap_number: 1, car_idx: 1, other_idx: null, about_you: null, text: "" };
  const all = [
    { ...event, kind: "winner" as const },
    { ...event, kind: "overtake" as const },
    { ...event, kind: "retired" as const, about_you: "other" as const },
  ];
  assert.equal(words.shownEvents(all, true, "all").length, 2);
  assert.equal(words.shownEvents(all, false, "end").length, 2);
});

test("tyre sets by compound", () => {
  const set = {
    actual_compound: "C3",
    visual_compound: "Soft",
    fitted: false,
    lap_delta_ms: null,
    life_span: null,
    usable_life: null,
  };
  assert.deepEqual(
    words.setGroups([
      { ...set, set_index: 0, wear_pct: 12, available: true },
      { ...set, set_index: 1, wear_pct: 3, available: false },
    ]),
    [{ tyre: "Soft", sets: 2, available: 1, mostWorn: 12 }],
  );
});

test("a race of Assetto Corsa: your place and your pit stops", () => {
  const lap = (lap_number: number, num_pit_stops: number, lap_time_ms: number | null = 80_000) =>
    ({ lap_number, num_pit_stops, lap_time_ms, car_position: 3 }) as LapRow;
  const laps = [lap(1, 0), lap(2, 0), lap(3, 1), lap(4, 1), lap(5, 2), lap(6, 2, null)];
  assert.deepEqual(words.pitStopLaps(laps), [3, 5]);
  assert.deepEqual(words.ownHeadline(laps), {
    title: "You were 3rd after lap 5.",
    sub: "2 pit stops, on laps 3 and 5.",
  });
  assert.deepEqual(words.ownHeadline([lap(1, 0, null)]), {
    title: "No lap of this race was finished.",
    sub: "No pit stop.",
  });
});
