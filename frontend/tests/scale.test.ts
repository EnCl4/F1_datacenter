import assert from "node:assert/strict";
import { test } from "node:test";
import {
  areaPath, byMetre, extent, lapScale, linePath, lowHigh, MARGIN, metreScale, partBetween, roundTicks, scale, spread, valueAt,
} from "../src/draw/scale.ts";
import { makeCursor } from "../src/draw/cursor.ts";

const metres = (n: number) => Array.from({ length: n }, (_, i) => i);

test("a metre becomes a pixel and the pixel the same metre again", () => {
  const x = metreScale([2100, 2600], 800);
  assert.equal(x.toPixel(2100), MARGIN.left);
  assert.equal(x.toPixel(2600), 800 - MARGIN.right);
  for (const metre of [2100, 2233, 2599.5]) assert.ok(Math.abs(x.toValue(x.toPixel(metre)) - metre) < 1e-9);
});

test("an axis can be turned around, and one value alone doesn't break it", () => {
  const y = scale(0, 10, 100, 0);
  assert.equal(y.toPixel(10), 0);
  assert.equal(y.toValue(75), 2.5);
  assert.ok(Number.isFinite(scale(5, 5, 0, 100).toPixel(5)));
});

test("rows are put at their own metre", () => {
  // Metre 2 has no row, and metre 4 has an empty value.
  const line = byMetre([0, 1, 3, 4, 5], [10, 11, 13, null, 15]);
  assert.equal(line.length, 6);
  assert.equal(valueAt(line, 3), 13);
  assert.equal(valueAt(line, 2), null);
  assert.equal(valueAt(line, 4), null);
  assert.equal(valueAt(line, 5), 15);
  assert.equal(valueAt(line, 6), null, "after the end of the lap");
  assert.equal(byMetre([], []).length, 0);
});

test("the reduction has at most 2 points per pixel, with the lowest and the highest", () => {
  const values = metres(5409).map((i) => 200 + 90 * Math.sin(i / 90) + ((i * 7919) % 13));
  values[2345] = 5;
  values[2346] = 900;
  const line = byMetre(metres(5409), values);
  const columns = 700;
  const segments = lowHigh(line, [0, 5408], columns);
  assert.equal(segments.length, 1);
  const points = segments[0];
  const columnOf = (metre: number) => Math.min(columns - 1, Math.floor((metre * columns) / 5408));
  const perColumn = new Map<number, number[]>();
  for (let i = 0; i < points.length; i += 2) {
    const column = columnOf(points[i]);
    perColumn.set(column, [...(perColumn.get(column) ?? []), points[i + 1]]);
    if (i) assert.ok(points[i] > points[i - 2], "in the order of the lap");
  }
  for (const [column, found] of perColumn) {
    const all = values.filter((_, i) => columnOf(i) === column);
    assert.ok(found.length <= 2);
    assert.equal(Math.min(...found), Math.min(...all));
    assert.equal(Math.max(...found), Math.max(...all));
  }
});

test("a narrow part keeps every metre", () => {
  const line = byMetre(metres(1000), metres(1000));
  const [points] = lowHigh(line, [300, 400], 700);
  assert.equal(points.length, 2 * 101);
  assert.deepEqual([points[0], points.at(-2)], [300, 400]);
});

test("a gap stays a gap, also inside one pixel", () => {
  const values: (number | null)[] = metres(1000).map(() => 7);
  for (let i = 400; i < 500; i++) values[i] = null;
  const wide = lowHigh(byMetre(metres(1000), values), [0, 999], 100);
  assert.equal(wide.length, 2);
  assert.ok(wide[0].at(-2)! < 400);
  assert.ok(wide[1][0] >= 500);

  // One column: the lowest is before the missing metre, the highest after it.
  const small = lowHigh(byMetre(metres(5), [1, 2, null, 4, 5]), [0, 4], 1);
  assert.deepEqual(small, [[0, 1], [4, 5]]);
  assert.deepEqual(lowHigh(byMetre(metres(3), [null, null, null]), [0, 2], 10), []);
});

test("paths are broken at gaps and hold no NaN", () => {
  const x = scale(0, 4, 0, 4);
  const y = scale(0, 5, 5, 0);
  assert.equal(linePath([[0, 1], [3, 4, 4, 5]], x, y), "M0 4h0M3 1L4 0");
  assert.equal(areaPath([[3, 4, 4, 5]], x, y, 0), "M3 5L3 1L4 0L4 5Z");
});

test("the range of values ignores missing ones and other parts", () => {
  const line = byMetre([0, 1, 2, 3], [100, 3, null, 8]);
  assert.deepEqual(extent([line], [1, 3]), [3, 8]);
  assert.equal(extent([line], [2, 2]), null);
});

test("a part needs 64 m, in either direction", () => {
  assert.equal(partBetween(100, 163), null);
  assert.deepEqual(partBetween(100, 164), [100, 164]);
  assert.deepEqual(partBetween(700, 100.4), [100, 700]);
});

test("texts move apart as little as possible and stay inside", () => {
  assert.deepEqual(spread([10, 50, 90], 20), [10, 50, 90]);
  assert.deepEqual(spread([50, 50], 20), [40, 60]);
  assert.deepEqual(spread([60, 50, 55], 10), [65, 45, 55], "the order stays");
  assert.deepEqual(spread([98, 99], 20, 0, 100), [80, 100]);
  assert.deepEqual(spread([], 20), []);
});

test("round ticks lie inside", () => {
  assert.deepEqual(roundTicks(-3.2, 9.1), [-2, 0, 2, 4, 6, 8]);
  assert.ok(roundTicks(0, 71).length <= 8);
});

test("every pixel belongs to a lap", () => {
  const x = lapScale(1, 71, 900, true);
  for (const lap of [1, 2, 44, 71]) assert.equal(x.toLap(x.toPixel(lap)), lap);
  assert.equal(x.toLap(-50), 1);
  assert.equal(x.toLap(5000), 71);
});

test("the pointer tells its listeners, until they stop", () => {
  const pointer = makeCursor(100);
  const heard: number[] = [];
  const stop = pointer.on((metre) => heard.push(metre));
  pointer.set(200);
  pointer.set(200);
  stop();
  pointer.set(300);
  assert.deepEqual(heard, [100, 200]);
  assert.equal(pointer.get(), 300);
});
