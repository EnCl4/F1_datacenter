import assert from "node:assert/strict";
import test from "node:test";
import {
  ago,
  battleTrend,
  differsShort,
  drivingTrend,
  eventText,
  gapTitle,
  lapNote,
  momentTime,
  noRival,
  problemWords,
  sectorsShown,
  setNote,
  setTitle,
  shortName,
  stints,
  stopOfLap,
} from "../src/pages/live/words.ts";
import { NOTHING, type LiveState } from "../src/live/types.ts";

const drive = {
  uid: "7", kind: "race" as const, track: null, length_m: 5000, laps_total: 30, me: 0,
  cars: [{ name: "PLAYER", number: 1 }, { name: "VAN DER BERG", number: 2 }, { name: null, number: 3 }],
  shape: null, earlier: null,
};
const state: LiveState = { ...NOTHING, drive };

test("names on the map are the last word, unless that is a number", () => {
  assert.equal(shortName("Van Der Berg"), "Berg");
  assert.equal(shortName("Driver #5"), "Driver #5");
  assert.equal(shortName(null), "");
});

test("the gap to a rival in words", () => {
  assert.equal(drivingTrend(-0.5, -1, false), "▼ 0.5 a lap, you catch it");
  assert.equal(drivingTrend(-0.5, 1, false), "▼ 0.5 a lap, it catches you");
  assert.equal(drivingTrend(1.2, -1, false), "▲ 1.2 a lap, it gets away");
  assert.equal(drivingTrend(1.2, 1, false), "▲ 1.2 a lap, you get away");
  assert.equal(drivingTrend(0.1, 1, false), "same as a lap ago");
  assert.equal(drivingTrend(null, 1, false), "new gap");
  assert.equal(drivingTrend(-0.5, 1, true), "in the pits");
  assert.equal(battleTrend(-0.5, false), "0.5 s closer than a lap ago");
  assert.equal(battleTrend(0.5, false), "0.5 s more than a lap ago");
  assert.equal(battleTrend(0, false), "steady");
  assert.equal(battleTrend(null, false), "no full lap to compare yet");
});

test("no rival: first, last or not known", () => {
  const cars = (mine: number) => [
    { pos: mine, out: false }, { pos: 1, out: false }, { pos: 2, out: false }, { pos: 3, out: true },
  ];
  const at = (mine: number) => ({ ...state, race: { cars: cars(mine) } }) as unknown as LiveState;
  assert.equal(noRival(at(1), -1), "You are first.");
  assert.equal(noRival(at(3), -1), "–");
  assert.equal(noRival(at(3), 1), "You are last.");
  assert.equal(noRival(at(1), 1), "–");
  assert.equal(noRival(state, -1), "–");
});

test("events in words", () => {
  const say = (kind: string, a: number | null, b: number | null = null, value: number | null = null) =>
    eventText({ t: 1, kind, a, b, value }, state, []);
  assert.equal(say("overtake", 0, 1), "You passed Van Der Berg");
  assert.equal(say("overtake", 1, 0), "Van Der Berg passed you");
  assert.equal(say("overtake", 1, 2), "Van Der Berg passed car 3");
  assert.equal(say("stop", 1, null, 17), "Van Der Berg stopped, now Medium");
  assert.equal(say("stop", 0, null, null), "You stopped");
  assert.equal(say("fastest", 1, null, 90500), "Fastest lap: Van Der Berg, 1:30.500");
  assert.equal(say("penalty", 0, null, 3), "3 s penalty for you");
  assert.equal(say("penalty", 1, null, 255), "Penalty for Van Der Berg");
  assert.equal(say("warning", 0), "Track-limit warning for you");
  assert.equal(say("retired", 1), "Van Der Berg is out");
  assert.equal(say("winner", 0), "You won the race");
  assert.equal(say("lap", 0, null, 90500), "Your lap: 1:30.500");
  assert.equal(
    eventText({ t: 1, kind: "lap", a: 0, b: null, value: 90500 }, state, [
      { lap: 14, ms: 90500 } as never,
    ]),
    "Lap 14: 1:30.500",
  );
  assert.equal(say("something_new", 1), null);
});

test("how long ago, and the lap time with one decimal", () => {
  assert.equal(ago(100, 31), "1:09");
  assert.equal(ago(null, 31), "");
  assert.equal(ago(10, 31), "0:00");
  assert.equal(momentTime(99240), "1:39.2");
  assert.equal(momentTime(null), "–");
});

test("the name of the reference lap", () => {
  const withReference = (from: string | null) =>
    ({ ...state, race: { reference: from === null ? null : { lap_ms: 1, from, differs: [] } } }) as unknown as LiveState;
  assert.equal(gapTitle(withReference("lap 5 of this drive"), "drive"), "Gap to your best lap, 5");
  assert.equal(gapTitle(withReference("lap 5 of this drive"), "all"), "Gap to lap 5, your best");
  assert.equal(gapTitle(withReference("lap 7 on 9 October 2026"), "drive"), "Gap to lap 7 on 9 October 2026");
  assert.equal(gapTitle(withReference(null), "drive"), "No best lap yet");
  assert.equal(gapTitle(state, "all"), "Gap to best lap");
});

test("Assetto Corsa is said to be recorded and not supported yet", () => {
  assert.deepEqual(problemWords({ problem: "assetto_corsa", port: null } as never, "waiting"), {
    title: "Assetto Corsa is being recorded",
    text: "The live page doesn't support it yet.",
  });
});

test("a sentence for each problem", () => {
  const say = (problem: string, status: string, port: number | null = null) =>
    problemWords({ problem, port } as never, status as never);
  assert.match(say("port", "no_recorder", 20779)!.text, /port 20779/);
  assert.equal(say("live_service", "waiting")!.title, "The live service isn't running");
  assert.match(say("live_service", "silent")!.text, /Close and open the recorder window/);
  assert.equal(say("recorder", "ended")!.title, "The recorder window was closed");
  assert.equal(say("unsupported", "waiting")!.title, "This game isn't supported yet");
  assert.match(say("incomplete", "live")!.title, /aren't complete/);
  assert.match(say("error", "live")!.title, /can't be read/);
  assert.equal(problemWords(null, "live"), null);
});

test("sectors of this lap, and of the last one at the start of a lap", () => {
  const laps = [{ lap: 2, ms: 90000, s1: 30000, s2: 31000, s3: 29000 }];
  const at = (sector: number, dist: number) =>
    ({ ...state, laps, fast: { lap: 3, sector, dist, s1: 29900, s2: 30900 } }) as unknown as LiveState;
  assert.deepEqual(sectorsShown(at(0, 100)), [30000, 31000, 29000]);
  assert.deepEqual(sectorsShown(at(0, 900)), [null, null, null]);
  assert.deepEqual(sectorsShown(at(1, 2000)), [29900, null, null]);
  assert.deepEqual(sectorsShown(at(2, 4000)), [29900, 30900, null]);
  assert.deepEqual(sectorsShown(state), [null, null, null]);
});

test("the tyres of the race so far, from the laps", () => {
  const lap = (n: number, tyre: number | null, stop = false) => ({ lap: n, tyre, stop }) as never;
  const laps = [lap(1, 16), lap(2, 16), lap(3, 16, true), lap(4, 16), lap(5, 17), lap(6, 17)];
  // The lap out still carries the old type in the game's data.
  assert.deepEqual(stints(laps, 7, 17), [
    { from: 1, to: 4, tyre: 16 },
    { from: 4, to: 7, tyre: 17 },
  ]);
  assert.deepEqual(stints([], 1, 16), [{ from: 1, to: 1, tyre: 16 }]);
  assert.deepEqual(stints(null, 5, null), [{ from: 1, to: 5, tyre: null }]);
});

test("a tyre set in words", () => {
  const set = { key: "17|18|20", type: 17, wear: 18, laps: 20, faster_s: -0.3, count: 2 };
  assert.equal(setTitle(set), "Medium 18 % worn ×2");
  assert.equal(setNote(set), "20 laps, 0.3 s a lap slower");
  assert.equal(setTitle({ ...set, wear: 0, count: 1 }), "Medium new");
  assert.equal(setTitle({ ...set, wear: null, count: 1 }), "Medium");
  assert.equal(setNote({ ...set, faster_s: 0.01, laps: 1 }), "1 lap, as fast as now");
  assert.equal(setNote({ ...set, faster_s: null, laps: null }), "laps not known");
});

test("why a lap doesn't count", () => {
  assert.equal(lapNote({ counts: true, why_not: null } as never, false), "");
  assert.equal(lapNote({ counts: true, why_not: null } as never, true), "best");
  assert.equal(lapNote({ counts: false, why_not: "invalidated" } as never, false), "track limits");
  assert.equal(lapNote({ counts: false, why_not: "out_lap" } as never, false), "out lap");
  assert.equal(lapNote({ counts: false, why_not: null } as never, false), "doesn't count");
  assert.equal(lapNote({ counts: null, why_not: null } as never, false), "");
});

test("a stop made on this lap", () => {
  const laps = [{ lap: 3, stop: true }] as never;
  assert.equal(stopOfLap({ ...state, laps, fast: { lap: 4, why_not: "out_lap", pit: 0 } } as never), true);
  assert.equal(stopOfLap({ ...state, fast: { lap: 4, why_not: null, pit: 2 } } as never), true);
  assert.equal(stopOfLap({ ...state, fast: { lap: 4, why_not: "first_lap", pit: 0 } } as never), false);
  assert.equal(stopOfLap(state), false);
});

test("what differs from the lap of the gap, short enough for one line", () => {
  assert.equal(differsShort(null), "");
  assert.equal(differsShort([]), "");
  assert.equal(differsShort(["tyre: medium, now soft"]), "Differs: tyre");
  assert.equal(
    differsShort([
      "type of session: qualifying 1, now race", "tyre: medium, now soft", "tyre age: 1 lap, now 4 laps",
      "fuel at the start: 10.0 kg, now 80.0 kg", "weather: Clear, now Overcast", "track: 30 °C, now 36 °C",
    ]),
    "Differs: session, tyre +4 more",
  );
});

test("the safety car in what happened", () => {
  const say = (value: number) => eventText({ t: 1, kind: "safety_car", a: null, b: null, value }, NOTHING, []);
  assert.equal(say(1), "Safety car");
  assert.equal(say(2), "Virtual safety car");
  assert.equal(say(0), "The safety car is in");
});
