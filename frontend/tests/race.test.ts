import assert from "node:assert/strict";
import test from "node:test";
import type { LapRow, RaceCar, RaceResult, StintRow } from "../src/api.ts";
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

// A race of Assetto Corsa: only your own car.

const lap = (lap_number: number, more: Partial<LapRow> = {}) =>
  ({ lap_number, lap_time_ms: 80_000, car_position: 3, num_pit_stops: 0, stint_index: 0, ...more }) as LapRow;
const stint = (stint_index: number, start_lap: number, num_laps: number, tyre: string) =>
  ({
    stint_index,
    start_lap,
    end_lap: num_laps ? start_lap + num_laps - 1 : null,
    num_laps,
    tyre_visual_compound_name: tyre,
  }) as StintRow;
const finished = { start_position: 12, ended_naturally: true };
const left = { start_position: 12, ended_naturally: false };

test("a finished race says the places at the start and the finish, without a stop", () => {
  const laps = [lap(1, { car_position: 2 }), lap(2, { car_position: 1 })];
  assert.deepEqual(words.ownHeadline(finished, laps), {
    title: "You finished 1st, from 12th on the grid.",
    sub: "No pit stop.",
  });
  assert.deepEqual(words.ownStops(laps, [stint(0, 1, 2, "Soft")]), []);
});

test("a race left early says on which lap", () => {
  const unfinished = [lap(1), lap(2), lap(3), lap(4, { lap_time_ms: null })];
  assert.deepEqual(words.ownHeadline(left, unfinished), {
    title: "You left the race on lap 4.",
    sub: "You started 12th. You were 3rd after lap 3. No pit stop.",
  });
  assert.equal(words.ownHeadline(left, [lap(1), lap(2)]).title, "You left the race on lap 3.");
  assert.equal(words.ownHeadline(left, []).title, "You left the race on lap 1.");
});

test("a place that isn't known is said, never written as 0", () => {
  assert.deepEqual(words.ownHeadline({ start_position: null, ended_naturally: true }, [lap(1)]), {
    title: "You finished 3rd.",
    sub: "Your place at the start is not available. No pit stop.",
  });
  assert.deepEqual(words.ownHeadline(finished, [lap(1, { car_position: 0 })]), {
    title: "You finished the race.",
    sub: "Your place at the finish is not available. You started 12th. No pit stop.",
  });
  assert.equal(
    words.ownHeadline({ ended_naturally: false }, [lap(1, { car_position: 0 })]).sub,
    "Your place at the start is not available. Your place after lap 1 is not available. No pit stop.",
  );
});

test("a stop with a change of tyres, and one without", () => {
  const laps = [
    lap(1),
    lap(2, { num_pit_stops: 1, pit_box_ms: 31_240 }),
    lap(3, { num_pit_stops: 1, stint_index: 1 }),
    lap(4, { num_pit_stops: 2, pit_box_ms: 5_000, stint_index: 1 }),
    lap(5, { num_pit_stops: 2, stint_index: 1 }),
  ];
  assert.deepEqual(words.ownStops(laps, [stint(0, 1, 2, "Medium"), stint(1, 3, 3, "Soft")]), [
    { lap: 2, text: "Lap 2: 31.2 s in the box. Tyre before: Medium. Tyre after: Soft." },
    { lap: 4, text: "Lap 4: 5.0 s in the box. Same tyres: Soft." },
  ]);
  assert.equal(words.ownHeadline(finished, laps).sub, "2 pit stops, on laps 2 and 4.");
});

test("a stop on the last lap has its tyres from the stint without a lap", () => {
  const laps = [lap(1), lap(2, { num_pit_stops: 1, pit_box_ms: 31_240 })];
  assert.deepEqual(words.ownStops(laps, [stint(0, 1, 2, "Medium"), stint(1, 3, 0, "Soft")]), [
    { lap: 2, text: "Lap 2: 31.2 s in the box. Tyre before: Medium. Tyre after: Soft." },
  ]);
});

test("a stop without a time or without tyres says so", () => {
  const laps = [lap(1, { num_pit_stops: 1, pit_box_ms: null })];
  assert.equal(
    words.ownStops(laps, [])[0].text,
    "Lap 1: the time in the box wasn't recorded. The tyres are not available.",
  );
});
