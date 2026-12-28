import assert from "node:assert/strict";
import { test } from "node:test";
import type { CircuitBest, Drive, Zone } from "../src/calls.ts";
import { fastestBest, headlineDrive, zoneToWorkOn } from "../src/pages/home/pick.ts";

const zone = (number: number, usual_loss_ms: number | null) => ({ number, usual_loss_ms }) as Zone;
const drive = (uid: string, full: number, counting: number) =>
  ({ session_uid: uid, num_full_laps: full, num_counting_laps: counting }) as Drive;

test("the zone to work on is the one with the highest usual loss", () => {
  assert.equal(zoneToWorkOn([zone(1, 80), zone(2, 320), zone(3, null)])?.number, 2);
});

test("there is no zone to work on when none loses enough to be written", () => {
  assert.equal(zoneToWorkOn([zone(1, -200), zone(2, 29), zone(3, null)]), null);
  assert.equal(zoneToWorkOn([]), null);
});

test("Home takes the newest counting lap, else the newest full lap", () => {
  const list = [drive("a", 0, 0), drive("b", 3, 0), drive("c", 2, 1)];
  assert.equal(headlineDrive(list)?.session_uid, "c");
  assert.equal(headlineDrive(list.slice(0, 2))?.session_uid, "b");
  assert.equal(headlineDrive(list.slice(0, 1)), null);
});

test("the big number of a circuit is the fastest of its best laps", () => {
  const best = [{ lap_time_ms: 96000 }, { lap_time_ms: 90000 }] as CircuitBest[];
  assert.equal(fastestBest(best)?.lap_time_ms, 90000);
  assert.equal(fastestBest([]), null);
});
