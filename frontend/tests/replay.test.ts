import assert from "node:assert/strict";
import { test } from "node:test";
import {
  directionAt, edgeArrow, gapAt, gapText, inside, makeLine, metreAt, nextZone, previousZone, stretches, turnTo,
  valueBetween, zoneAt, type Line,
} from "../src/draw/replayed.ts";

type Row = number | null;
/** A made-up lap on a straight road to the east. `time` gives the ms at each metre. */
function lap(length: number, time: (metre: number) => Row, place: (metre: number) => Row = (m) => m) {
  const distance_m = Array.from({ length: length + 1 }, (_, i) => i);
  return { distance_m, time_ms: distance_m.map(time), x: distance_m.map(place), z: distance_m.map((m) => (place(m) === null ? null : 0)) };
}
const line = (...of: Parameters<typeof lap>): Line => makeLine(lap(...of))!;
const close = (a: number, b: number, within = 1e-6) => assert.ok(Math.abs(a - b) <= within, `${a} is not ${b}`);

test("a car is between two metres in a straight line of time", () => {
  const car = line(1000, (m) => m * 20);
  close(metreAt(car, 0), 0);
  close(metreAt(car, 210), 10.5);
  close(metreAt(car, 99999), 1000);
  for (const metre of [0, 0.25, 333.3, 1000]) close(metreAt(car, valueBetween(car.time, metre)), metre);
});

test("a gap in the recording doesn't stop, move or hide the car", () => {
  const gone = (m: number) => m > 300 && m < 500;
  const car = line(1000, (m) => (gone(m) ? null : m * 20), (m) => (gone(m) ? null : m));
  for (let ms = 0; ms < 20000; ms += 100) close(metreAt(car, ms), ms / 20);
  close(valueBetween(car.x, 400.5), 400.5);
});

test("the last metre counts, also when the rows before it are missing", () => {
  const short = lap(1000, (m) => m * 20);
  const rows = short.distance_m.map((_, i) => i).filter((i) => i !== 998 && i !== 999);
  const pick = (values: Row[]) => rows.map((i) => values[i]);
  const car = makeLine({ distance_m: pick(short.distance_m), time_ms: pick(short.time_ms), x: pick(short.x), z: pick(short.z) })!;
  assert.deepEqual(car.known, [0, 1000]);
  close(metreAt(car, 19990), 999.5);
});

test("time never goes back: the lap time at the last metre decides", () => {
  const car = line(100, (m) => (m === 100 ? 1978 : m * 20));
  assert.equal(car.time.at(-1), 1978);
  for (let i = 1; i <= 100; i++) assert.ok(car.time[i] >= car.time[i - 1]);
  assert.equal(car.recorded[99], 1980);
});

test("a race from a place after the line: the car stands there until its first time", () => {
  const car = line(1000, (m) => (m < 200 ? null : 800 + (m - 200) * 20));
  assert.deepEqual([car.first, car.known], [200, [200, 1000]]);
  assert.equal(metreAt(car, 0), 200);
  close(metreAt(car, 1000), 210);
});

test("a recording that began late: the car goes evenly to where it is known", () => {
  const car = line(1000, (m) => (m < 200 ? null : m * 20));
  assert.equal(car.first, 0);
  close(metreAt(car, 2000), 100);
});

test("a missing place is the one of the other lap", () => {
  const other = lap(1000, (m) => m * 20, (m) => m + 3);
  const car = makeLine(lap(1000, (m) => m * 20, (m) => (m < 200 ? null : m)), other)!;
  assert.deepEqual([car.x[100], car.x[300]], [103, 300]);
});

test("without two times or any place there is nothing to replay", () => {
  assert.equal(makeLine(lap(10, () => null)), null);
  assert.equal(makeLine(lap(10, (m) => (m === 4 ? 80 : null))), null);
  assert.equal(makeLine(lap(10, (m) => m, () => null)), null);
});

test("the difference is the one at the place of your car", () => {
  const you = line(1000, (m) => m * 21);
  const other = line(1000, (m) => (m > 300 && m < 500 ? null : m * 20));
  close(gapAt(you, other, 200)!, 200);
  close(gapAt(you, other, 200.5)!, 200.5);
  assert.equal(gapAt(you, other, 400), null);
  assert.equal(gapAt(you, line(600, (m) => m * 20), 700), null);
});

test("the difference in words", () => {
  assert.deepEqual(gapText(230, 14.4, "lap 3"), ["0.23 s", "14 m behind lap 3"]);
  assert.deepEqual(gapText(-230, -14.4, "lap 3"), ["0.23 s", "14 m ahead of lap 3"]);
  assert.deepEqual(gapText(4, 0.2, "lap 3"), ["0.00 s", "level with lap 3"]);
  assert.deepEqual(gapText(230, 9, "lap 3", true), ["0.23 s", "9 m behind lap 3, which is at the line"]);
  assert.deepEqual(gapText(230, 0, "lap 3", true), ["0.23 s", "behind lap 3 at the line"]);
  assert.equal(gapText(null, 9, "lap 3")[0], "–");
});

test("zones: only the part that is shown, next, previous and nearest", () => {
  const zones = [[1, 0, 500], [2, 500, 900], [3, 900, 1000]].map(([number, start_m, end_m]) => ({ number, start_m, end_m }));
  const all = stretches(zones, [0, 1000]);
  assert.deepEqual(stretches(zones, [600, 900]), [{ number: 2, from: 600, to: 900 }]);
  const numbers = (metre: number) => [previousZone, zoneAt, nextZone].map((find) => find(all, metre)?.number);
  assert.deepEqual(numbers(0), [3, 1, 2]);
  assert.deepEqual(numbers(500), [1, 2, 3]);
  assert.deepEqual(numbers(700), [2, 2, 3]);
  assert.deepEqual(numbers(1000), [3, 3, 1]);
  assert.equal(nextZone([], 5), undefined);
  assert.equal(zoneAt([], 5), undefined);
});

test("the camera turns the short way", () => {
  close(turnTo(3, -3), 2 * Math.PI - 6);
  close(turnTo(-3, 3), 6 - 2 * Math.PI);
  close(turnTo(0.5 + 6 * Math.PI, 0.7), 0.2);
  close(directionAt(line(100, (m) => m), 0), 0);
});

test("the arrow is at the edge of the free part, towards the other car", () => {
  const free = { left: 100, top: 20, right: 500, bottom: 380 };
  const up = edgeArrow(free, [300, 200], [300, -900]);
  assert.deepEqual([up.x, up.y, up.angle], [300, 20, -Math.PI / 2]);
  for (let turn = 0; turn < 12; turn++) {
    const to = [300 + 5000 * Math.cos(turn / 2), 200 + 5000 * Math.sin(turn / 2)] as const;
    const { x, y } = edgeArrow(free, [300, 200], to);
    assert.ok(inside({ left: 99.9, top: 19.9, right: 500.1, bottom: 380.1 }, x, y));
  }
});
