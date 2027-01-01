import assert from "node:assert/strict";
import { test } from "node:test";
import type { LapRow, StintRow, Zone } from "../src/api.ts";
import { drivenStints, firstToWorkOn, lapTimes, rankZones, sectorsOf } from "../src/pages/drive/summary.ts";

const zone = (number: number, usual_loss_ms: number | null) => ({ number, usual_loss_ms }) as Zone;

test("zones are ranked by usual loss, without one last", () => {
  const zones = [zone(1, -40), zone(2, null), zone(3, 320), zone(4, 0)];
  assert.deepEqual(
    rankZones(zones).map((z) => z.number),
    [3, 4, 1, 2],
  );
});

test("there is no zone to work on when none costs 30 ms", () => {
  assert.equal(firstToWorkOn([zone(1, 29), zone(2, -500)]), null);
  assert.equal(firstToWorkOn([zone(1, null)]), null);
  assert.equal(firstToWorkOn([]), null);
  assert.equal(firstToWorkOn([zone(1, 10), zone(2, 30)])?.number, 2);
});

test("the chart of lap times holds every full lap and says when one is below the scale", () => {
  const lap = (lap_number: number, lap_time_ms: number | null) =>
    ({ lap_number, lap_time_ms }) as LapRow;
  const some = lapTimes([lap(1, 90000), lap(2, 130000), lap(3, null)]);
  assert.equal(some.full.length, 2);
  assert.deepEqual([some.fastest, some.cut], [90000, true]);
  assert.equal(lapTimes([lap(1, 90000), lap(2, 91000)]).cut, false);
  const slow = { lap_number: 2, lap_time_ms: 99000, counts: true } as LapRow;
  assert.deepEqual([lapTimes([lap(1, 90000), slow]).slowest], [99000]);
  assert.equal(lapTimes([]).full.length, 0);
});

test("the sector columns are as many as the circuit's", () => {
  const laps = [
    { sector1_ms: 1, sector2_ms: 2, sector3_ms: 3, sectors_ms: [10, 20, 30, 40, 50] },
    { sector1_ms: 4, sector2_ms: 5, sector3_ms: 6, sectors_ms: [10, null, null, null, null] },
  ] as unknown as LapRow[];
  const ac = sectorsOf(laps, true);
  assert.equal(ac.names.length, 5);
  assert.deepEqual(ac.of(laps[1]), [10, null, null, null, null]);
  const f1 = sectorsOf(laps, false);
  assert.deepEqual(f1.names, ["Sector 1", "Sector 2", "Sector 3"]);
  assert.deepEqual(f1.of(laps[0]), [1, 2, 3]);
  assert.deepEqual(sectorsOf([{ sectors_ms: null } as unknown as LapRow], true).names, []);
});

test("a stint without a lap is not named for Assetto Corsa", () => {
  const stints = [{ num_laps: 2 }, { num_laps: 0 }] as StintRow[];
  assert.deepEqual(drivenStints(stints, true), [stints[0]]);
  assert.equal(drivenStints(stints, false), stints, "F1 23 stays as it is");
});
