import assert from "node:assert/strict";
import test from "node:test";
import { PLAN_KEY, PlanBook, plannedSet, plannedTyre, type PlanStorage } from "../src/live/plan.ts";
import { NOTHING, type LiveState, type TyreSet } from "../src/live/types.ts";

const set = (type: number, wear = 0, laps = 28): TyreSet => ({
  key: `${type}|${wear}|${laps}`, type, wear, laps, faster_s: 0, count: 1,
});

function race(lap = 10, stops: number | null = 0, uid = "77"): LiveState {
  return {
    ...NOTHING,
    drive: { uid, kind: "race", laps_total: 20, me: 1 },
    fast: { lap },
    race: { cars: [null, { stops }], sets: [set(7), set(17), set(16, 41, 11), set(16)] },
  } as unknown as LiveState;
}

function browser(): PlanStorage & { held: Map<string, string> } {
  const held = new Map<string, string>();
  return {
    held,
    getItem: (key) => held.get(key) ?? null,
    setItem: (key, value) => void held.set(key, value),
    removeItem: (key) => void held.delete(key),
  };
}

test("what isn't chosen at first: the next lap, and the first set of the list", () => {
  const store = browser();
  const book = new PlanBook(() => store);
  assert.equal(book.current(race()), null);
  book.choose(race(), { lap: 14 });
  assert.deepEqual(JSON.parse(store.held.get(PLAN_KEY)!), {
    uid: "77", stops: 0, lap: 14, set: "16|0|28", by: "engineer",
  });
  book.clear();
  assert.equal(book.current(race()), null);
  assert.deepEqual(
    [book.choose(race(), { set: "17|0|28" })!.lap, book.choose(race(20), {})!.set],
    [11, "17|0|28"],
  );
  book.clear();
  assert.equal(book.choose(race(20), {})!.lap, 20);
});

test("a change keeps the rest, and the lap stays inside the race", () => {
  const store = browser();
  const book = new PlanBook(() => store);
  book.choose(race(), { lap: 14, set: "17|0|28" });
  assert.deepEqual([book.choose(race(), { lap: 99 })!.lap, book.current(race())!.set], [20, "17|0|28"]);
  assert.equal(book.choose(race(), { lap: 3 })!.lap, 10);
  // A lap that has passed stays when only the tyre changes (R4.11).
  assert.equal(book.choose(race(12), { set: "16|0|28" })!.lap, 10);
});

test("a plan is empty after a stop, and there again after a flashback before it", () => {
  const book = new PlanBook(((store) => () => store)(browser()));
  book.choose(race(), { lap: 14 });
  assert.equal(book.current(race(15, 0))!.lap, 14);
  assert.equal(book.current(race(15, 1)), null);
  assert.equal(book.current(race(14, 0))!.lap, 14);
  assert.equal(book.choose(race(15, 1), { lap: 18 })!.stops, 1);
});

test("a reload keeps the plan, a new drive doesn't", () => {
  const store = browser();
  new PlanBook(() => store).choose(race(), { lap: 14 });
  const reloaded = new PlanBook(() => store);
  // Before the messages are there, nothing is shown and nothing is lost.
  assert.equal(reloaded.current(NOTHING), null);
  assert.equal(reloaded.current(race(10, null)), null);
  assert.equal(reloaded.current(race())!.lap, 14);
  assert.equal(reloaded.current(race(10, 0, "78")), null);
});

test("a browser that refuses to store: it works until the reload, and says so", () => {
  const refuse = () => {
    throw new Error("SecurityError");
  };
  const full = browser();
  full.setItem(PLAN_KEY, JSON.stringify({ uid: "77", stops: 0, lap: 12, set: null, by: "engineer" }));
  full.setItem = refuse;
  for (const storage of [refuse, () => full]) {
    const book = new PlanBook(storage);
    book.choose(race(), { lap: 14 });
    assert.equal(book.stored, false);
    assert.equal(book.current(race())!.lap, 14);
    book.clear();
    assert.equal(book.current(race()), null);
  }
  const good = new PlanBook(() => browser());
  good.choose(race(), {});
  assert.equal(good.stored, true);
});

test("what isn't a plan is no plan", () => {
  const store = browser();
  const book = new PlanBook(() => store);
  for (const text of ["", "{", "null", "3", "[]", '{"uid":"77"}',
    '{"uid":"77","stops":0,"lap":"14","set":null,"by":"engineer"}',
    '{"uid":"77","stops":0,"lap":14,"set":3,"by":"engineer"}',
    '{"uid":"77","stops":0,"lap":14,"set":null,"by":"someone"}']) {
    store.held.set(PLAN_KEY, text);
    assert.equal(book.current(race()), null, text);
  }
});

test("Strategists never replaces the engineer for the same stop", () => {
  const store = browser();
  const book = new PlanBook(() => store);
  const theirs = { uid: "77", stops: 0, lap: 16, set: "17|0|28", by: "strategists" as const };
  assert.equal(book.offer(theirs), true);
  assert.equal(book.current(race())!.lap, 16);
  assert.equal(book.choose(race(), { lap: 14 })!.by, "engineer");
  assert.equal(book.offer(theirs), false);
  assert.equal(book.current(race())!.lap, 14);
  assert.equal(book.offer({ ...theirs, stops: 1 }), true);
  assert.equal(book.current(race(15, 1))!.by, "strategists");
});

test("no plan outside a race", () => {
  const book = new PlanBook(() => browser());
  const trial = race();
  trial.drive!.kind = "trial";
  assert.equal(book.choose(trial, { lap: 14 }), null);
  assert.equal(book.choose(NOTHING, { lap: 14 }), null);
});

test("the planned set is found by what it is, not by its place", () => {
  const plan = new PlanBook(() => browser()).choose(race(), { set: "16|41|11" })!;
  assert.equal(plannedSet(race(), plan)!.laps, 11);
  const gone = race();
  gone.race!.sets = [set(17)];
  assert.equal(plannedSet(gone, plan), null);
  assert.equal(plannedTyre(plan), "Soft");
  assert.equal(plannedTyre({ ...plan, set: null }), null);
});
