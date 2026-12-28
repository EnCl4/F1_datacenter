/**
 * The only place that formats a number (design 3).
 *
 * Times go in as whole milliseconds, as the server sends them. A missing value (`null`,
 * `undefined` or not a number) comes out as "–". No JSX here: `npm test` loads this file.
 */

export const MISSING = "–";
/** A real minus sign, as wide as the plus. */
export const MINUS = "−";
/** A zone difference below this is "equal" (R6.5). */
export const EQUAL_BELOW_MS = 30;

type Value = number | null | undefined;

const known = (value: Value): value is number =>
  typeof value === "number" && Number.isFinite(value);

/** 82758 -> "1:22.758". */
export function lapTime(ms: Value): string {
  if (!known(ms) || ms <= 0) return MISSING;
  const whole = Math.round(ms);
  const rest = ((whole % 60000) / 1000).toFixed(3).padStart(6, "0");
  return `${Math.floor(whole / 60000)}:${rest}`;
}

/** 28123 -> "28.123". */
export function sectorTime(ms: Value): string {
  return known(ms) && ms > 0 ? (ms / 1000).toFixed(3) : MISSING;
}

/** A length of time without a sign: 320 -> "0.32". The page writes the " s". */
export function seconds(ms: Value, digits = 2): string {
  return known(ms) ? (Math.abs(ms) / 1000).toFixed(digits) : MISSING;
}

/** "+6", "−6", and "±0" for what rounds to zero. */
export function signed(value: Value, digits = 0): string {
  if (!known(value)) return MISSING;
  const size = Math.abs(value);
  const sign = size < 0.5 * 10 ** -digits ? "±" : value > 0 ? "+" : MINUS;
  return sign + size.toFixed(digits);
}

/** 1234 -> "+1.234". The page writes the " s". */
export function signedSeconds(ms: Value, digits = 3): string {
  return known(ms) ? signed(ms / 1000, digits) : MISSING;
}

/** The difference in one zone: "equal", or "+0.34 s". `unit` is "" in a column of seconds. */
export function zoneDiff(ms: Value, unit = " s"): string {
  if (!known(ms)) return MISSING;
  return Math.abs(ms) < EQUAL_BELOW_MS ? "equal" : signedSeconds(ms, 2) + unit;
}

export function number(value: Value, digits = 0): string {
  if (!known(value)) return MISSING;
  const size = Math.abs(value).toFixed(digits);
  return value < 0 && Number(size) !== 0 ? MINUS + size : size;
}

const withUnit = (value: Value, digits: number, unit: string) =>
  known(value) ? number(value, digits) + unit : MISSING;

export const percent = (value: Value, digits = 1) => withUnit(value, digits, "%");
export const kg = (value: Value, digits = 1) => withUnit(value, digits, " kg");
export const celsius = (value: Value) => withUnit(value, 0, "°C");
export const metres = (value: Value) => withUnit(value, 0, " m");

/** How long a drive or a month took: "36 min", "1 h 39 min". */
export function minutes(totalSeconds: Value): string {
  if (!known(totalSeconds)) return MISSING;
  if (totalSeconds < 60) return "less than 1 min";
  const all = Math.round(totalSeconds / 60);
  return all < 60 ? `${all} min` : `${Math.floor(all / 60)} h ${all % 60} min`;
}

// --- dates ----------------------------------------------------------------------------
// Days and times are those of this computer.

// Making a formatter is slow, and the list of drives asks for hundreds of dates.
const style = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-GB", options);
const SHORT = style({ day: "numeric", month: "short" });
const DAY_MONTH = style({ day: "numeric", month: "long" });
const LONG = style({ day: "numeric", month: "long", year: "numeric" });
const MONTH = style({ month: "long", year: "numeric" });

function dated(iso: string, format: Intl.DateTimeFormat): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? MISSING : format.format(date);
}

/** "9 Dec" */
export const dayShort = (iso: string) => dated(iso, SHORT);
/** "9 December" */
export const dayMonth = (iso: string) => dated(iso, DAY_MONTH);
/** "9 December 2026" */
export const dayLong = (iso: string) => dated(iso, LONG);
/** "December 2026", from "2026-12". */
export const monthName = (month: string) => dated(`${month}-01T12:00:00`, MONTH);

const two = (n: number) => String(n).padStart(2, "0");

/** "08:05" */
export function clock(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? MISSING : `${two(date.getHours())}:${two(date.getMinutes())}`;
}

/** "2026-12-09", as a date field gives it. "" when there is no date. */
export function localDay(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

/** "2026-12", as the address of Month holds it. */
export const localMonth = (iso: string) => localDay(iso).slice(0, 7);

// --- words ----------------------------------------------------------------------------

/** 1 -> "1st", 11 -> "11th", 22 -> "22nd". */
export function ordinal(n: Value): string {
  if (!known(n)) return MISSING;
  const tens = n % 100;
  const end = tens >= 11 && tens <= 13 ? "th" : (["th", "st", "nd", "rd"][n % 10] ?? "th");
  return `${n}${end}`;
}

/** "1 lap", "2 laps". */
export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

const SESSION_TYPES: Record<string, string> = {
  "Time Trial": "Time trial",
  OSQ: "One-shot qualifying",
  "Short Q": "Short qualifying",
  "Short P": "Short practice",
};

/** The server's `session_type_name` in plain words. */
export const sessionType = (name: string) => SESSION_TYPES[name] ?? name;

const EXCLUSIONS: Record<string, string> = {
  invalidated: "Invalidated",
  in_lap: "In lap",
  out_lap: "Out lap",
  pit: "Pit lap",
  safety_car: "Safety car",
  first_lap: "First lap",
  incomplete: "Incomplete",
};

/** Why a lap doesn't count, from the server's code. "" for a lap that counts. */
export const exclusion = (reason: string | null | undefined) =>
  reason ? (EXCLUSIONS[reason] ?? reason) : "";
