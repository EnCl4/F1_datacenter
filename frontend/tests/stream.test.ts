import assert from "node:assert/strict";
import test from "node:test";
import { LiveStore, normalize, type Source } from "../src/live/stream.ts";
import type { PlanStorage } from "../src/live/plan.ts";
import * as ac from "./ac_drive.ts";

/** A stand-in for EventSource: the test says what arrives. */
class Fake implements Source {
  static all: Fake[] = [];
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  private readonly heard = new Map<string, (event: { data: string }) => void>();
  constructor() {
    Fake.all.push(this);
  }
  addEventListener(type: string, listener: (event: { data: string }) => void): void {
    this.heard.set(type, listener);
  }
  close(): void {
    this.closed = true;
  }
  send(type: string, data: unknown): void {
    this.heard.get(type)!({ data: typeof data === "string" ? data : JSON.stringify(data) });
  }
}

function memory(): PlanStorage {
  const kept = new Map<string, string>();
  return {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
    removeItem: (key) => void kept.delete(key),
  };
}

function open() {
  Fake.all = [];
  const clock = { now: 1000 };
  const timers: { run: () => void; ms: number }[] = [];
  const storage = memory();
  const store = new LiveStore({
    source: () => new Fake(),
    now: () => clock.now,
    storage: () => storage,
    later: (run, ms) => {
      const timer = { run, ms };
      timers.push(timer);
      return () => void timers.splice(timers.indexOf(timer), 1);
    },
  });
  store.start();
  const source = () => Fake.all.at(-1)!;
  return { store, clock, timers, source };
}

const STATE = { state: "live", silent_s: null, reading: false, problem: null, port: null };
const DRIVE = { uid: "7", kind: "race", me: 0, laps_total: 30, length_m: 5000, cars: [{ name: "A", number: 1 }] };
const FAST = { t: 10, lap: 3, dist: 100, gap: 0.2, pit: 0, pos: 4, cars: [[1, 2, null, 0]] };
const RACE = { cars: [{ pos: 1, stops: 0 }], safety_car: 0, sets: [{ key: "16|0|28", type: 16, wear: 0, laps: 28, count: 1 }] };

test("connecting, then what the server says", () => {
  const { store, source } = open();
  assert.equal(store.status(), "connecting");
  source().onopen!();
  source().send("state", { ...STATE, state: "waiting" });
  assert.equal(store.status(), "waiting");
  source().send("state", { ...STATE, state: "no_recorder", problem: "port", port: 20779 });
  assert.equal(store.status(), "no_recorder");
  assert.equal(store.data.state?.port, 20779);
  assert.equal(store.data.state?.problem, "port");
});

test("a broken stream says so, and is opened again after 2 s", () => {
  const { store, source, timers } = open();
  source().onopen!();
  source().send("state", STATE);
  source().onerror!();
  assert.equal(store.status(), "lost");
  assert.equal(Fake.all[0].closed, true);
  const retry = timers.find((t) => t.ms === 2000)!;
  retry.run();
  assert.equal(Fake.all.length, 2);
  // Still lost until the new one answers.
  assert.equal(store.status(), "lost");
  source().onopen!();
  source().send("state", STATE);
  assert.equal(store.status(), "live");
});

test("a stream that stalls never looks live", () => {
  const { store, source, clock } = open();
  source().onopen!();
  source().send("state", STATE);
  clock.now += 2500;
  assert.equal(store.status(), "live");
  assert.equal(store.stale(), false);
  clock.now += 2000;
  assert.equal(store.status(), "silent");
  assert.equal(store.stalled(), true);
  assert.equal(store.stale(), true);
  assert.equal(store.silentSeconds(), 4);
});

test("waiting has a heartbeat: without it the library is gone", () => {
  const { store, source, clock } = open();
  source().onopen!();
  source().send("state", { ...STATE, state: "waiting" });
  clock.now += 4000;
  assert.equal(store.status(), "lost");
});

test("silence is counted on between the server's messages", () => {
  const { store, source, clock } = open();
  source().onopen!();
  source().send("state", { ...STATE, state: "silent", silent_s: 12 });
  assert.equal(store.silentSeconds(), 12);
  assert.equal(store.stale(), true);
  clock.now += 2100;
  assert.equal(store.silentSeconds(), 14);
});

test("values don't look live when the packets can't be read, or the drive has ended", () => {
  const { store, source } = open();
  source().onopen!();
  source().send("state", { ...STATE, problem: "error" });
  assert.equal(store.stale(), true);
  source().send("state", { ...STATE, problem: "incomplete" });
  assert.equal(store.stale(), false);
  source().send("state", { ...STATE, state: "ended", problem: "recorder" });
  assert.equal(store.stale(), true);
});

test("a new drive takes everything of the old one away", () => {
  const { store, source } = open();
  source().onopen!();
  source().send("state", STATE);
  source().send("drive", DRIVE);
  source().send("fast", FAST);
  source().send("race", RACE);
  source().send("laps", [{ lap: 1, ms: 1000, counts: true }]);
  source().send("drive", { ...DRIVE, track: "Monza" });
  assert.equal(store.data.fast?.lap, 3, "the same drive keeps its values");
  source().send("drive", { ...DRIVE, uid: "8" });
  assert.equal(store.data.fast, null);
  assert.equal(store.data.race, null);
  assert.equal(store.data.laps, null);
  assert.equal(store.data.state?.state, "live");
});

test("a broken message is left out", () => {
  const { store, source } = open();
  source().onopen!();
  source().send("fast", "{not json");
  assert.equal(store.data.fast, null);
  source().send("drive", { uid: "7" });
  assert.equal(store.data.drive?.kind, null);
  assert.deepEqual(store.data.drive?.cars, []);
});

test("a message with a field taken away gets null or an empty list in its place", () => {
  assert.equal(normalize("car", {})!.tyres.length, 4);
  assert.equal(normalize("car", {})!.tyres[2].wear, null);
  assert.equal(normalize("car", {})!.engine_c, null);
  assert.deepEqual(normalize("fast", {})!.cars, []);
  assert.deepEqual(normalize("race", {})!.cars, []);
  assert.equal(normalize("race", {})!.sets, null);
  assert.deepEqual(normalize("laps", null), []);
  assert.equal(normalize("laps", [{}])![0].ms, null);
  assert.deepEqual(normalize("log", [null, { kind: "lap" }])!.length, 1);
  assert.equal(normalize("state", {})!.state, "waiting");
  assert.equal(normalize("state", {})!.problem, null);
  assert.equal(normalize("drive", null), null);
});

test("warnings and the plan follow every message", () => {
  const { store, source } = open();
  source().onopen!();
  source().send("state", STATE);
  source().send("drive", DRIVE);
  source().send("fast", FAST);
  source().send("race", RACE);
  assert.equal(store.plan, null);
  store.choose({ lap: 4 });
  assert.equal(store.plan?.lap, 4);
  assert.equal(store.plan?.set, "16|0|28");
  // At once, not with the next message.
  assert.equal(store.warnings[0]?.title, "Stop next lap");
  assert.equal(store.book.stored, true);
});

test("the gap around the lap starts again with each lap", () => {
  const { store, source } = open();
  source().onopen!();
  source().send("drive", DRIVE);
  for (let dist = 0; dist <= 80; dist += 4) source().send("fast", { ...FAST, t: dist, dist, gap: dist / 100 });
  assert.equal(store.curve.length, 11, "one point every 8 m");
  source().send("fast", { ...FAST, t: 90, lap: 4, dist: 3 });
  assert.equal(store.curve.length, 1);
  source().send("fast", { ...FAST, t: 91, lap: 4, dist: 40, pit: 1 });
  assert.equal(store.curve.length, 0);
});

test("listeners hear every message, and nothing after closing", () => {
  const { store, source } = open();
  let heard = 0;
  store.subscribe(() => heard++);
  source().onopen!();
  source().send("state", STATE);
  assert.ok(heard >= 1);
  const before = heard;
  store.close();
  assert.equal(source().closed, true);
  source().send("state", STATE);
  assert.equal(heard, before);
});

test("places that aren't places are left out, not drawn", () => {
  const drive = normalize("drive", { uid: "1", shape: [[0, 0], null, [1], [2, "x"], [3, 4]] })!;
  assert.deepEqual(drive.shape, [[0, 0], [3, 4]]);
  const race = normalize("race", { yellow_parts: [null, [10, 20]], reference: { differs: [null, "tyre: a, now b"] } })!;
  assert.deepEqual(race.yellow_parts, [[10, 20]]);
  assert.deepEqual(race.reference!.differs, ["tyre: a, now b"]);
});

test("a page left and shown again connects anew, and doesn't look live until it has", () => {
  const { store, source } = open();
  source().onopen!();
  source().send("state", STATE);
  source().send("drive", DRIVE);
  assert.equal(store.status(), "live");
  const first = source();
  store.close();
  assert.equal(first.closed, true);
  store.start();
  assert.notEqual(source(), first);
  assert.equal(store.status(), "connecting");
});

/** What the server sends of Assetto Corsa, in its order. */
function assetto(source: Fake, change: { drive?: object; fast?: object; car?: object } = {}) {
  source.send("drive", { ...ac.DRIVE, ...change.drive });
  source.send("race", ac.RACE);
  source.send("car", { ...ac.CAR, ...change.car });
  source.send("laps", ac.LAPS);
  source.send("fast", { ...ac.FAST, ...change.fast });
}

test("a drive of Assetto Corsa has its own shapes, and F1 23 after it takes it away", () => {
  const { store, source } = open();
  source().onopen!();
  source().send("state", STATE);
  source().send("drive", DRIVE);
  source().send("fast", FAST);
  assert.equal(store.data.drive?.uid, "7");
  assert.equal(store.ac.drive, null);

  assetto(source(), { car: { damage: [0, 0, 0, 0, 0] } });
  assert.equal(store.data.drive, null);
  assert.equal(store.data.fast, null);
  assert.equal(store.data.state?.state, "live");
  assert.equal(store.ac.drive?.game, "assetto_corsa");
  assert.equal(store.ac.fast?.delta_ms, -180);
  assert.deepEqual(store.ac.fast?.sectors, [30120, null, null]);
  assert.equal(store.ac.race?.place, 3);
  assert.equal(store.ac.laps?.[0].ms, 92000);
  source().send("log", []);
  assert.deepEqual(store.warnings, []);
  source().send("car", { ...ac.CAR, damage: [2, 0, 0, 0, 0] });
  assert.deepEqual(store.warnings.map((w) => w.title), ["New damage"]);

  // Another drive of the same game: nothing of the last one stays.
  source().send("drive", { ...ac.DRIVE, uid: "124" });
  assert.equal(store.ac.car, null);
  assert.equal(store.ac.laps, null);
  assert.deepEqual(store.warnings, []);

  source().send("drive", { ...DRIVE, game: "f1_23" });
  source().send("fast", FAST);
  assert.equal(store.ac.drive, null);
  assert.equal(store.ac.fast, null);
  assert.equal(store.data.drive?.uid, "7");
  assert.equal(store.data.fast?.lap, 3);
});

test("a pause of Assetto Corsa looks old at once, as long as it says so", () => {
  const { store, source, clock } = open();
  source().onopen!();
  source().send("state", STATE);
  assetto(source());
  assert.equal(store.stale(), false);
  source().send("fast", { ...ac.FAST, paused: true });
  assert.equal(store.paused(), true);
  assert.equal(store.stale(), true);
  source().send("state", { ...STATE, state: "silent", silent_s: 2 });
  assert.equal(store.paused(), true);
  // No copy any more: the game is gone, and it isn't known whether it is still paused.
  clock.now += 4000;
  source().send("state", { ...STATE, state: "silent", silent_s: 6 });
  assert.equal(store.paused(), false);
  assert.equal(store.stale(), true);
  source().send("state", STATE);
  source().send("fast", ac.FAST);
  assert.equal(store.stale(), false);
  source().send("fast", { ...ac.FAST, paused: true });
  source().send("state", { ...STATE, state: "ended" });
  assert.equal(store.paused(), false);
});
