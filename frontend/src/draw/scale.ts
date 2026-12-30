/** From values to pixels and back, and as few points as a line needs. No drawing here. */

/** Values as the server sends them: `null` is a missing one. */
export type Values = readonly (number | null | undefined)[];

/**
 * Room beside the plot of every chart by distance, in pixels. The unrolled map uses the
 * same, so that a metre has the same x in both (R5.10).
 */
export const MARGIN = { left: 52, right: 14 };

/** Room beside every chart by lap. `names` is the right side when lines have names there. */
export const LAP_MARGIN = { left: 64, right: 16, names: 120 };

/** Shortest part of a lap that can be selected, in metres (R5.6). */
export const SHORTEST_PART = 64;

export type Range = readonly [from: number, to: number];

export const clamp = (value: number, low: number, high: number): number =>
  Math.max(low, Math.min(high, value));

export interface Scale {
  toPixel(value: number): number;
  toValue(pixel: number): number;
}

/** `from` is drawn at pixel `first` and `to` at pixel `last`. */
export function scale(from: number, to: number, first: number, last: number): Scale {
  const perValue = (last - first) / (to - from || 1);
  return {
    toPixel: (value) => first + (value - from) * perValue,
    toValue: (pixel) => from + (pixel - first) / (perValue || 1),
  };
}

/** The x scale of every chart by distance, and of the unrolled map. */
export const metreScale = (range: Range, width: number): Scale =>
  scale(range[0], range[1], MARGIN.left, Math.max(MARGIN.left + 1, width - MARGIN.right));

/**
 * One value per metre: place `i` is metre `i`, and NaN where the lap has none. Rows can't be
 * used as metres, because many laps lack a row near the end.
 */
export function byMetre(metres: Values, values: Values): Float64Array {
  let last = -1;
  for (const metre of metres) if (metre != null && metre > last) last = metre;
  const line = new Float64Array(Math.round(last) + 1).fill(NaN);
  for (let row = 0; row < metres.length; row++) {
    const metre = metres[row];
    const value = values[row];
    if (metre != null && metre >= 0 && value != null) line[Math.round(metre)] = value;
  }
  return line;
}

/** The value at the nearest metre, or `null` when it is missing. */
export function valueAt(line: Float64Array, metre: number): number | null {
  const value = line[Math.round(metre)];
  return value === undefined || Number.isNaN(value) ? null : value;
}

/** Lowest and highest value of all lines between two metres, or `null` without any. */
export function extent(lines: readonly Float64Array[], [from, to]: Range): [number, number] | null {
  let low = Infinity;
  let high = -Infinity;
  for (const line of lines) {
    const end = Math.min(line.length - 1, Math.floor(to));
    for (let i = Math.max(0, Math.ceil(from)); i <= end; i++) {
      if (line[i] < low) low = line[i];
      if (line[i] > high) high = line[i];
    }
  }
  return low <= high ? [low, high] : null;
}

/** A line without gaps: metre, value, metre, value... */
export type Segment = number[];

/**
 * At most 2 points for each of `columns` pixels: its lowest and its highest value, in the
 * order they come. A missing metre always ends a segment, so a gap stays a gap.
 */
export function lowHigh(line: Float64Array, [from, to]: Range, columns: number): Segment[] {
  const start = Math.max(0, Math.ceil(from));
  const end = Math.min(line.length - 1, Math.floor(to));
  const perMetre = columns / (to - from || 1);
  const segments: Segment[] = [];
  const lastGap = new Int32Array(Math.max(0, end - start + 1)); // up to each metre
  let gap = -1;
  let drawn = -1;
  let low = -1;
  let high = -1;
  let column = -1;

  const add = (metre: number) => {
    if (!segments.length || lastGap[metre - start] > drawn) segments.push([]);
    segments[segments.length - 1].push(metre, line[metre]);
    drawn = metre;
  };
  const finishColumn = () => {
    if (low < 0) return;
    add(Math.min(low, high));
    if (low !== high) add(Math.max(low, high));
    low = high = -1;
  };

  for (let i = start; i <= end; i++) {
    const next = Math.min(columns - 1, Math.floor((i - from) * perMetre));
    if (next !== column) finishColumn();
    column = next;
    const missing = Number.isNaN(line[i]);
    if (missing) gap = i;
    lastGap[i - start] = gap;
    if (missing) continue;
    if (low < 0 || line[i] < line[low]) low = i;
    if (high < 0 || line[i] > line[high]) high = i;
  }
  finishColumn();
  return segments;
}

const round = (pixel: number) => Math.round(pixel * 10) / 10;

/** The `d` of an SVG path. A single point becomes a dot, with round line ends. */
export function linePath(segments: readonly Segment[], x: Scale, y: Scale): string {
  let d = "";
  for (const s of segments) {
    for (let i = 0; i < s.length; i += 2)
      d += `${i ? "L" : "M"}${round(x.toPixel(s[i]))} ${round(y.toPixel(s[i + 1]))}`;
    if (s.length === 2) d += "h0";
  }
  return d;
}

/** The same line, closed down to `base`, to be filled. */
export function areaPath(segments: readonly Segment[], x: Scale, y: Scale, base: number): string {
  let d = "";
  const floor = round(y.toPixel(base));
  for (const s of segments) {
    d += `M${round(x.toPixel(s[0]))} ${floor}`;
    for (let i = 0; i < s.length; i += 2)
      d += `L${round(x.toPixel(s[i]))} ${round(y.toPixel(s[i + 1]))}`;
    d += `L${round(x.toPixel(s[s.length - 2]))} ${floor}Z`;
  }
  return d;
}

/** The part between two metres in the right order, or `null` if it is too short to select. */
export function partBetween(a: number, b: number): Range | null {
  const from = Math.round(Math.min(a, b));
  const to = Math.round(Math.max(a, b));
  return to - from >= SHORTEST_PART ? [from, to] : null;
}

/**
 * Moves places apart until they are at least `gap` from each other, as little as possible,
 * and keeps them between `low` and `high` when there is room. The order stays.
 */
export function spread(places: readonly number[], gap: number, low = -Infinity, high = Infinity): number[] {
  const order = places.map((_, i) => i).sort((a, b) => places[a] - places[b] || a - b);
  // Without the gaps, places that are too close are out of order: join them at their middle.
  const groups: { sum: number; count: number }[] = [];
  order.forEach((i, rank) => {
    groups.push({ sum: places[i] - rank * gap, count: 1 });
    for (;;) {
      const [a, b] = groups.slice(-2);
      if (!b || a.sum / a.count <= b.sum / b.count) break;
      groups.splice(-2, 2, { sum: a.sum + b.sum, count: a.count + b.count });
    }
  });
  const result = new Array<number>(places.length);
  const room = Math.max(low, high - (places.length - 1) * gap);
  let rank = 0;
  for (const group of groups)
    for (let n = 0; n < group.count; n++, rank++)
      result[order[rank]] = clamp(group.sum / group.count, low, room) + rank * gap;
  return result;
}

/** Round numbers between two values, for an axis: at most about `most` of them. */
export function roundTicks(low: number, high: number, most = 7): number[] {
  const rough = Math.max(high - low, 1e-9) / most;
  const ten = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((n) => n * ten).find((s) => s >= rough) ?? 10 * ten;
  const ticks: number[] = [];
  for (let n = Math.ceil(low / step); n * step <= high; n++) ticks.push(+(n * step).toPrecision(12));
  return ticks;
}

/** One column per lap, from the first to the last lap. All charts of a page share it. */
export interface LapScale {
  /** Width of one lap. */
  step: number;
  /** Middle of a lap. */
  toPixel(lap: number): number;
  /** The nearest lap, never outside the chart. */
  toLap(pixel: number): number;
}

export function lapScale(first: number, last: number, width: number, names: boolean): LapScale {
  const right = names ? Math.min(LAP_MARGIN.names, width * 0.2) : LAP_MARGIN.right;
  const step = Math.max(1, width - LAP_MARGIN.left - right) / Math.max(1, last - first + 1);
  return {
    step,
    toPixel: (lap) => LAP_MARGIN.left + (lap - first + 0.5) * step,
    toLap: (pixel) => clamp(Math.floor((pixel - LAP_MARGIN.left) / step) + first, first, last),
  };
}
