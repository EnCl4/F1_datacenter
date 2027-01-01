import assert from "node:assert/strict";
import { test } from "node:test";
import {
  between, boxOf, brakingAndThrottle, fit, fitScale, lostAndGained, makeRoad, nearestMetre, outlinePath, outlineSize,
  placeNumbers, roomFor, sameRoad, toPixels, unroll, type Road,
} from "../src/draw/geometry.ts";
import { metreScale, type Range } from "../src/draw/scale.ts";

const metres = (n: number) => Array.from({ length: n }, (_, i) => i);
const close = (a: number, b: number, within: number, what = "") =>
  assert.ok(Math.abs(a - b) <= within, `${what} ${a} is not within ${within} of ${b}`);

/** A made-up lap: 1000 m east, a half circle to the south, 1000 m back, and a half circle. */
function track(shorter = 1) {
  const turn = 400;
  const radius = turn / Math.PI;
  const place = (m: number): [number, number] => {
    if (m <= 1000) return [m, 0];
    if (m <= 1000 + turn) {
      const a = (m - 1000) / radius;
      return [1000 + radius * Math.sin(a), radius - radius * Math.cos(a)];
    }
    if (m <= 2000 + turn) return [1000 - (m - 1000 - turn), 2 * radius];
    const a = (m - 2000 - turn) / radius;
    return [-radius * Math.sin(a), radius + radius * Math.cos(a)];
  };
  const all = metres(2801).map(place);
  return { m: metres(2801), x: all.map((p) => p[0] * shorter), z: all.map((p) => p[1] * shorter) };
}
const lap = track();
const road = makeRoad(lap.m, lap.x, lap.z)!;
const drawn = (r: Road, flat: number, range: Range, width = 900, height = 500) =>
  toPixels(unroll(r, flat), fit(boxOf(unroll(r, flat), range), width, height, roomFor(flat)));

test("x goes right, z goes down, both at the same scale", () => {
  const p = drawn(road, 0, [0, 2800]);
  assert.ok(p.x[900] > p.x[100], "east is right");
  close(p.y[900], p.y[100], 1e-6);
  assert.ok(p.y[1900] > p.y[500], "larger z is lower");
  const right = (p.x[1000] - p.x[0]) / 1000;
  const down = (p.y[1400] - p.y[1000]) / (800 / Math.PI);
  close(right, down, 1e-3, "scale");
  // Seen from above, this lap turns clockwise: its area is plus when y goes down.
  let area = 0;
  for (let i = 1; i < 2801; i++) area += p.x[i - 1] * p.y[i] - p.x[i] * p.y[i - 1];
  assert.ok(area > 0, "not mirrored");
  for (let i = 0; i < 2801; i++) assert.ok(p.x[i] >= 0 && p.x[i] <= 900 && p.y[i] >= 0 && p.y[i] <= 500);
});

test("the road keeps the places of the lap", () => {
  const shape = unroll(road, 0);
  for (const i of [500, 1200, 2000, 2800]) {
    close(shape.x[i], lap.x[i] - lap.x[0], 1e-6);
    close(shape.y[i], lap.z[i] - lap.z[0], 1e-6);
  }
});

test("unrolled, every metre has the x of the charts, whole or in part", () => {
  // The way driven is 3 % shorter than the lap distance, as in real laps.
  const short = track(0.97);
  const r = makeRoad(short.m, short.x, short.z)!;
  for (const range of [[0, 2800], [900, 1500]] as Range[]) {
    for (const width of [500, 1400]) {
      const flat = drawn(r, 1, range, width, 230);
      const chart = metreScale(range, width);
      for (let i = range[0]; i <= range[1]; i += 50) {
        close(flat.x[i], chart.toPixel(i), 0.01, `metre ${i}`);
        close(flat.y[i], 115, 1e-6);
      }
    }
  }
});

test("missing places: the road goes on behind them, and stays as long as the lap", () => {
  const x: (number | null)[] = [...lap.x];
  for (let i = 300; i < 500; i++) x[i] = null;
  // The last two metres have no row at all.
  const r = makeRoad(lap.m.slice(0, -2), x.slice(0, -2), lap.z.slice(0, -2), 2800)!;
  assert.equal(r.count, 2801);
  assert.equal(r.missing[299], 0);
  assert.equal(r.missing[400], 1);
  assert.equal(r.missing[2800], 1);
  const shape = unroll(r, 0);
  close(shape.x[2000], lap.x[2000], 1e-6);
  close(drawn(r, 1, [0, 2800]).x[2700], metreScale([0, 2800], 900).toPixel(2700), 0.01);
  assert.ok(shape.x.every(Number.isFinite) && shape.y.every(Number.isFinite));
  assert.equal(makeRoad(lap.m, lap.m.map(() => null), lap.z), null);
});

test("a place can miss at the start, and the car can stand still", () => {
  const r = makeRoad([0, 1, 2, 3, 4], [null, 5, 5, 6, 7], [null, 1, 1, 1, 1])!;
  assert.ok(r.heading.every(Number.isFinite));
  assert.equal(unroll(r, 0).x[4], 2);
});

test("the direction has no jump of a full turn", () => {
  for (let i = 1; i < road.count; i++) assert.ok(Math.abs(road.heading[i] - road.heading[i - 1]) < 0.1);
  close(road.heading[2799] - road.heading[1], 2 * Math.PI, 0.02);
  assert.ok(sameRoad(road, makeRoad([...lap.m], [...lap.x], [...lap.z])!));
  assert.ok(!sameRoad(road, makeRoad(track(0.9).m, track(0.9).x, track(0.9).z)!));
});

test("the nearest metre of the road", () => {
  const p = drawn(road, 0, [0, 2800]);
  assert.equal(nearestMetre(p, road, p.x[700], p.y[700] + 10, [0, 2800]), 700);
  assert.equal(nearestMetre(p, road, p.x[700], p.y[700], [800, 1500], 5), null, "outside the part");
  assert.equal(nearestMetre(p, road, 450, 250, [0, 2800], 20), null, "too far away");
});

// ---------- lost and gained

/** Running difference from a rate in ms per metre for each stretch. */
const difference = (...stretches: [length: number, rate: number][]) => {
  const gap = [0];
  for (const [length, rate] of stretches) for (let i = 0; i < length; i++) gap.push(gap[gap.length - 1] + rate);
  return gap;
};

test("lost and gained start where the 192 m around them grow or shrink enough", () => {
  const gap = difference([1000, 0], [500, 0.5], [1000, 0], [500, -0.5], [1000, 0]);
  const parts = lostAndGained(metres(gap.length), gap, 1);
  assert.deepEqual(parts.map((p) => p.kind), ["loss", "gain"]);
  // The window holds more than 0.175 ms per metre once 68 of its 192 m are in the stretch.
  close(parts[0].from, 1000 + 68 - 96, 1);
  close(parts[0].to, 1500 - 68 + 96, 1);
  close(parts[1].from, 2500 + 68 - 96, 1);
});

test("0.175 ms per metre is the limit", () => {
  const steady = (rate: number) => lostAndGained(metres(2001), difference([2000, rate]));
  assert.deepEqual(steady(0.17), []);
  assert.deepEqual(steady(0.18), [{ from: 0, to: 2000, kind: "loss" }]);
  assert.deepEqual(steady(-0.17), []);
  assert.deepEqual(steady(-0.18), [{ from: 0, to: 2000, kind: "gain" }]);
});

test("a part shorter than 64 m takes the kind before it", () => {
  // Two jumps back of 20 ms, `apart` metres from each other, in a steady loss. Only a window
  // with both of them is below the limit, so that part is 192 - `apart` metres long.
  const parts = (apart: number) => {
    const gap = difference([500, 0.3], [1, -20], [apart, 0.3], [1, -20], [500, 0.3]);
    return lostAndGained(metres(gap.length), gap, 1);
  };
  assert.deepEqual(parts(150), [{ from: 0, to: 1152, kind: "loss" }]);
  const [first, second] = parts(100);
  assert.deepEqual([first.kind, second.kind], ["loss", "loss"]);
  close(second.from - first.to, 92, 2);
});

test("a short first part stays, because nothing is before it", () => {
  const parts = lostAndGained(metres(2001), difference([30, 2], [1970, 0]));
  assert.equal(parts[0].kind, "loss");
  assert.equal(parts[0].from, 0);
});

test("looked at every 8 m, as the app does, the parts are the same within 8 m", () => {
  const gap = difference([1000, 0], [500, 0.5], [1000, 0], [500, -0.5], [1000, 0]);
  const fine = lostAndGained(metres(gap.length), gap, 1);
  const coarse = lostAndGained(metres(gap.length), gap);
  assert.equal(coarse.length, 2);
  coarse.forEach((part, i) => {
    assert.equal(part.kind, fine[i].kind);
    close(part.from, fine[i].from, 8);
    close(part.to, fine[i].to, 8);
  });
});

test("missing metres stay without a colour, and don't hide the parts next to them", () => {
  const gap: (number | null)[] = difference([2000, 0.5]);
  for (let i = 700; i < 900; i++) gap[i] = null;
  assert.deepEqual(lostAndGained(metres(2001), gap, 1), [
    { from: 0, to: 699, kind: "loss" },
    { from: 900, to: 2000, kind: "loss" },
  ]);
  // Without the last 2 rows, the part ends with the lap.
  assert.equal(lostAndGained(metres(1999), difference([1998, 0.5]))[0].to, 1998);
  assert.deepEqual(lostAndGained([], []), []);
});

test("alone: thick above 5 % brake, thin from 95 % throttle", () => {
  const throttle = [1, 1, 0.95, 0.94, 0, 0, 0, 1, null, 1];
  const brake = [0, 0, 0, 0, 0.05, 0.06, 1, 0.5, null, 0];
  assert.deepEqual(brakingAndThrottle(metres(10), brake, throttle), [
    { from: 0, to: 3, kind: "gain" },
    { from: 5, to: 7, kind: "loss" },
    { from: 9, to: 9, kind: "gain" },
  ]);
});

// ---------- numbers and outlines

test("zone numbers cover neither the road nor each other", () => {
  const p = drawn(road, 0, [0, 2800]);
  const spots = [150, 950, 1000, 1050, 1200, 2000, 2790];
  const size = { width: 900, height: 500, radius: 14, line: 13 };
  const offsets = placeNumbers(p, road.heading, spots, size);
  const places = spots.map((m, i) => [p.x[m] + offsets[i][0], p.y[m] + offsets[i][1]]);
  places.forEach(([x, y], i) => {
    for (let m = 0; m < 2801; m++) assert.ok(Math.hypot(p.x[m] - x, p.y[m] - y) > 14 + 13 / 2, `number ${i} covers metre ${m}`);
    for (const [x2, y2] of places.slice(i + 1)) assert.ok(Math.hypot(x - x2, y - y2) >= 28);
    assert.ok(x >= 14 && x <= 886 && y >= 14 && y <= 486);
  });
});

test("a box between two others", () => {
  assert.deepEqual(between([0, 10, 0, 20], [10, 20, 10, 10], 0.5), [5, 15, 5, 15]);
});

test("each outline fills its own box", () => {
  const small = [[0, 0], [100, 0], [100, 50]] as const;
  const large = [[-400, 0], [400, 1000]] as const;
  assert.deepEqual(outlineSize(large), [800, 1000]);
  assert.equal(fitScale(large, 200, 100), 0.1);
  assert.equal(fitScale(small, 200, 100), 2);
  assert.equal(outlinePath(small, 2), "M-100.0 -50.0L100.0 -50.0L100.0 50.0Z");
});
