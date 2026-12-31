/**
 * What the Car page chooses from the server's answers. It only picks, groups and writes:
 * no driving number is worked out here (design D1). No JSX: `npm test` loads this file.
 */
import type { LapCarRow, LapRow, Wheel } from "../../api.ts";
import * as format from "../../format.ts";

export const CORNERS: readonly Wheel[] = ["fl", "fr", "rl", "rr"];
export const CORNER_NAMES: Record<Wheel, string> = {
  fl: "Front left",
  fr: "Front right",
  rl: "Rear left",
  rr: "Rear right",
};

export type PerCorner<T> = Record<Wheel, T>;

export const perCorner = <T>(value: (wheel: Wheel) => T): PerCorner<T> => ({
  fl: value("fl"),
  fr: value("fr"),
  rl: value("rl"),
  rr: value("rr"),
});

/** `surface_in` and `surface_out` are only Assetto Corsa's; its `surface` is the middle. */
export type Metric = "core" | "surface_in" | "surface" | "surface_out" | "brake" | "pressure" | "wear";

interface MetricInfo {
  name: string;
  unit: string;
  digits: number;
  /** The name of the trace column without its wheel. None: no value around the circuit. */
  channel: "tyre_inner" | "tyre_surface" | "tyre_surface_in" | "tyre_surface_out" | "brake" | "pressure" | null;
}

export const METRICS: Record<Metric, MetricInfo> = {
  core: { name: "Core temperature", unit: "°C", digits: 0, channel: "tyre_inner" },
  surface_in: { name: "Inner surface temperature", unit: "°C", digits: 0, channel: "tyre_surface_in" },
  surface: { name: "Surface temperature", unit: "°C", digits: 0, channel: "tyre_surface" },
  surface_out: { name: "Outer surface temperature", unit: "°C", digits: 0, channel: "tyre_surface_out" },
  brake: { name: "Brake peak", unit: "°C", digits: 0, channel: "brake" },
  pressure: { name: "Pressure", unit: "psi", digits: 1, channel: "pressure" },
  wear: { name: "Wear", unit: "%", digits: 0, channel: null },
};

export const isMetric = (name: string | undefined): name is Metric =>
  name !== undefined && Object.prototype.hasOwnProperty.call(METRICS, name);

/** The values of the tyres that a game gives, in the order of the buttons. */
export const metricsOf = (assettoCorsa: boolean): readonly Metric[] =>
  assettoCorsa
    ? ["core", "surface_in", "surface", "surface_out", "brake", "pressure", "wear"]
    : ["core", "surface", "brake", "pressure", "wear"];

export const metricInfo = (metric: Metric, assettoCorsa: boolean): MetricInfo =>
  assettoCorsa && metric === "surface"
    ? { ...METRICS.surface, name: "Middle surface temperature" }
    : METRICS[metric];

/** What the page says when the car has no value of this kind at all (feature 012, R5.6). */
export const notAvailable = (metric: Metric): string =>
  `${metric === "brake" ? "Brake temperature" : metricInfo(metric, true).name} is not available for this car.`;

/**
 * The game's five values of damage, of a scale that isn't known: only whether there is any
 * (feature 012, C11). Never a number, nor which part.
 */
export function damageWords(damage: readonly number[] | null | undefined): "Damaged" | "No damage" | null {
  if (!damage) return null;
  return damage.some((value) => value > 0) ? "Damaged" : "No damage";
}

/** The value of one tyre on one lap. Temperatures and pressure are the lap's average. */
export function tyreValue(
  metric: Metric,
  wheel: Wheel,
  car: LapCarRow | undefined,
  lap: LapRow | undefined,
): number | null {
  if (metric === "wear") return lap?.[`tyre_wear_${wheel}`] ?? null;
  const column = {
    core: `tyre_inner_avg_${wheel}`,
    surface_in: `tyre_surface_in_avg_${wheel}`,
    surface: `tyre_surface_avg_${wheel}`,
    surface_out: `tyre_surface_out_avg_${wheel}`,
    brake: `brake_max_${wheel}`,
    pressure: `pressure_avg_${wheel}`,
  }[metric] as keyof LapCarRow;
  return (car?.[column] as number | null | undefined) ?? null;
}

type Values = readonly (number | null | undefined)[];

const known = (values: Values): number[] =>
  values.filter((v): v is number => typeof v === "number" && Number.isFinite(v));

/** The lowest and highest value, or `null` without any. */
export function extremes(values: Values): [number, number] | null {
  const found = known(values);
  return found.length ? [Math.min(...found), Math.max(...found)] : null;
}

/** The value a series had every time, if it has two or more and they never differ. */
export function constant(values: Values): number | null {
  const found = known(values);
  if (found.length < 2) return null;
  // Stored as 32-bit numbers: only a real change counts.
  return found.every((v) => Math.abs(v - found[0]) < 0.001) ? found[0] : null;
}

/**
 * R8.4: the value of each tyre if none of them ever changes, else `null`. The tyres may
 * differ from each other, as front and rear pressures do.
 */
export function fixedTyres(series: PerCorner<Values>): PerCorner<number | null> | null {
  const same = perCorner((w) => constant(series[w]));
  const any = CORNERS.some((w) => same[w] !== null);
  const moving = CORNERS.some((w) => same[w] === null && known(series[w]).length > 0);
  return any && !moving ? same : null;
}

/** The tyres that show the highest value, as written: two that read the same are both named. */
export function highest(values: PerCorner<number | null>, digits: number): Wheel[] {
  const range = extremes(CORNERS.map((w) => values[w]));
  if (!range) return [];
  const top = format.number(range[1], digits);
  return CORNERS.filter((w) => values[w] !== null && format.number(values[w], digits) === top);
}

/** "a", "a and b", "a, b and c". */
export function list(words: readonly string[]): string {
  if (words.length < 2) return words[0] ?? "";
  return `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

/** The sentence at the top of the tyres view. */
export function tyreSentence(
  metric: Metric,
  lap: number,
  values: PerCorner<number | null>,
): string {
  const { digits, unit } = METRICS[metric];
  const top = highest(values, digits);
  if (!top.length) return `There is no value of this kind for lap ${lap}.`;
  const written = `${format.number(values[top[0]], digits)} ${unit}`;
  const thing = metric === "brake" ? "brake" : "tyre";
  if (top.length === 4) {
    const when = metric === "wear" ? `after lap ${lap}` : `on lap ${lap}`;
    return `All four ${thing}s show ${written} ${when}.`;
  }
  const names = list(top.map((w, i) => (i ? CORNER_NAMES[w].toLowerCase() : CORNER_NAMES[w])));
  const many = top.length > 1;
  const be = many ? "are" : "is";
  if (metric === "wear") return `${names} ${be} most worn: ${written} after lap ${lap}.`;
  if (metric === "pressure") {
    return `${names} ${many ? "have" : "has"} the highest pressure on lap ${lap}: ${written}.`;
  }
  const brake = metric === "brake" ? (many ? " brakes" : " brake") : "";
  return `${names}${brake} ${be} hottest on lap ${lap}: ${written}.`;
}

/** What to say when no tyre value changes in the drive (R8.4). */
export function fixedSentences(
  metric: Metric,
  values: PerCorner<number | null>,
): { title: string; detail: string | null } {
  const { digits, unit } = METRICS[metric];
  const written = perCorner((w) => format.number(values[w], digits));
  if (metric === "wear" && CORNERS.every((w) => values[w] === null || values[w] === 0)) {
    return { title: "Tyre wear is off in this drive.", detail: null };
  }
  const thing = metric === "brake" ? "brake" : "tyre";
  const have = CORNERS.filter((w) => values[w] !== null);
  if (have.every((w) => written[w] === written[have[0]])) {
    return {
      title: `The game kept every ${thing} at ${written[have[0]]} ${unit} in this drive.`,
      detail: null,
    };
  }
  const each = list(have.map((w) => `${CORNER_NAMES[w].toLowerCase()} ${written[w]} ${unit}`));
  return {
    title: `The game kept each ${thing} at one value in this drive.`,
    detail: `${each[0].toUpperCase()}${each.slice(1)}.`,
  };
}

// --- around the circuit -------------------------------------------------------------------

/** A colour between cool (0) and hot (1), from the variables of both modes. */
export const heat = (share: number): string =>
  `color-mix(in oklab, var(--h5) ${Math.round(Math.min(1, Math.max(0, share)) * 100)}%, var(--h1))`;

export const shareOf = (value: number, [low, high]: [number, number]): number =>
  (value - low) / (high - low || 1);

/**
 * The lap cut into short stretches of one colour, for the map. A missing value leaves a
 * gap. Stretches of the same colour next to each other are joined.
 */
export function heatRuns(
  metres: readonly number[],
  values: Values,
  range: [number, number],
  every = 16,
  levels = 24,
): { from: number; to: number; colour: string }[] {
  const runs: { from: number; to: number; level: number }[] = [];
  for (let i = 0, next = 0; i < metres.length; i = next) {
    next = i + 1;
    while (next < metres.length && metres[next] - metres[i] < every) next++;
    const value = known(values.slice(i, next))[0];
    if (value === undefined) continue;
    const level = Math.round(shareOf(value, range) * levels);
    const to = metres[Math.min(next, metres.length - 1)];
    const last = runs[runs.length - 1];
    if (last && last.level === level && last.to === metres[i]) last.to = to;
    else runs.push({ from: metres[i], to, level });
  }
  return runs.map(({ from, to, level }) => ({ from, to, colour: heat(level / levels) }));
}

/** The metre of the highest value, or `null` without any. */
export function peakMetre(metres: readonly number[], values: Values): number | null {
  let at: number | null = null;
  let top = -Infinity;
  values.forEach((value, i) => {
    if (typeof value === "number" && value > top) [at, top] = [metres[i], value];
  });
  return at;
}

/** The number of the zone that holds a metre. */
export const zoneAt = (
  zones: readonly { number: number; start_m: number; end_m: number }[],
  metre: number,
): number | null => zones.find((z) => metre >= z.start_m && metre <= z.end_m)?.number ?? null;

// --- what the game numbers ------------------------------------------------------------------

/** ERS deploy modes and fuel mixes as F1 23 numbers them. */
export const ERS_MODES: Record<string, string> = {
  "0": "None",
  "1": "Medium",
  "2": "Hotlap",
  "3": "Overtake",
};
export const FUEL_MIXES: Record<string, string> = {
  "0": "Lean",
  "1": "Standard",
  "2": "Rich",
  "3": "Max",
};

/** "1,3" -> "Medium, Overtake". An unknown code is shown as it came. */
export function codes(raw: string | null, names: Record<string, string> = {}): string {
  if (!raw) return format.MISSING;
  return raw
    .split(",")
    .map((code) => names[code.trim()] ?? code.trim())
    .join(", ");
}

export const DAMAGE = [
  ["damage_front_left_wing", "frontLeftWing", "Front left wing"],
  ["damage_front_right_wing", "frontRightWing", "Front right wing"],
  ["damage_rear_wing", "rearWing", "Rear wing"],
  ["damage_floor", "floor", "Floor"],
  ["damage_diffuser", "diffuser", "Diffuser"],
  ["damage_sidepod", "sidepod", "Sidepod"],
  ["damage_gearbox", "gearbox", "Gearbox"],
  ["damage_engine", "engine", "Engine"],
] as const;
