import assert from "node:assert/strict";
import { test } from "node:test";
import type { CircuitBest, Drive, Zone } from "../src/api.ts";
import { fastestBest, gameShown, headlineDrive, zoneToWorkOn } from "../src/pages/home/pick.ts";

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

test("Home opens with the game of the newest drive, or the one asked for", () => {
  const of = (game: string) => ({ game }) as Drive;
  const both = [of("assetto_corsa"), of("f1_23")];
  assert.equal(gameShown(both, undefined), "assetto_corsa");
  assert.equal(gameShown(both, "f1_23"), "f1_23");
  assert.equal(gameShown(both, "no_such_game"), "assetto_corsa");
  assert.equal(gameShown([of("f1_23")], "assetto_corsa"), "f1_23");
  assert.equal(gameShown([], undefined), "f1_23");
});
