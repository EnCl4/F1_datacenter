/**
 * The sentences of the live page, and the few things it works out to write them. No JSX
 * here: `npm test` loads this file.
 */
import { exclusion, lapTime, MISSING, number } from "../../format.ts";
import type { Status } from "../../live/stream.ts";
import {
  carName,
  isRace,
  known,
  tyreName,
  type LiveLap,
  type LiveState,
  type LogEntry,
  type StateMessage,
  type TyreSet,
} from "../../live/types.ts";

/** Below this, a gap counts as the same as a lap ago. */
const STEADY_S = 0.15;
/** For so long into a lap, the sectors of the one before stay. */
const LAST_SECTORS_M = 700;

/** "Van Der Berg" -> "Berg", as a label beside a car. A number stays with its word. */
export function shortName(name: string | null): string {
  if (!name) return "";
  const last = name.split(" ").pop()!;
  return /\p{L}{2,}/u.test(last) ? last : name;
}

export function nameOf(state: LiveState, car: number | null): string {
  if (car === null) return MISSING;
  if (car === state.drive?.me) return "You";
  return carName(state, car) ?? `car ${state.drive?.cars[car]?.number ?? car + 1}`;
}

/** Under the big gap while driving. `side` is -1 ahead, 1 behind. */
export function drivingTrend(change: number | null, side: -1 | 1, inPits: boolean): string {
  if (inPits) return "in the pits";
  if (!known(change)) return "new gap";
  if (Math.abs(change) < STEADY_S) return "same as a lap ago";
  const size = number(Math.abs(change), 1);
  if (change < 0) return `▼ ${size} a lap, ${side < 0 ? "you catch it" : "it catches you"}`;
  return `▲ ${size} a lap, ${side < 0 ? "it gets away" : "you get away"}`;
}

export function battleTrend(change: number | null, inPits: boolean): string {
  if (inPits) return "In the pits";
  if (!known(change)) return "no full lap to compare yet";
  if (Math.abs(change) < STEADY_S) return "steady";
  const size = number(Math.abs(change), 1);
  return `${size} s ${change < 0 ? "closer" : "more"} than a lap ago`;
}

/** What stands where a rival would be. Only said when it is sure. */
export function noRival(state: LiveState, side: -1 | 1): string {
  const me = state.drive?.me;
  const cars = state.race?.cars;
  const mine = known(me) ? cars?.[me]?.pos : null;
  if (!cars || !known(mine)) return MISSING;
  if (side < 0) return mine === 1 ? "You are first." : MISSING;
  const last = cars.every((c) => !c || c.out || (known(c.pos) && c.pos <= mine));
  return last ? "You are last." : MISSING;
}

/** One line of "What happened", null for a kind this page doesn't know. */
export function eventText(
  event: LogEntry,
  state: LiveState,
  laps: readonly LiveLap[],
): string | null {
  const { kind, a, b, value } = event;
  const me = state.drive?.me;
  const who = nameOf(state, a);
  const mine = a !== null && a === me;
  switch (kind) {
    // The value is the safety car that came out, 0 when it went in.
    case "safety_car":
      return value === 2 ? "Virtual safety car" : value === 0 ? "The safety car is in" : "Safety car";
    case "overtake":
      if (mine) return `You passed ${nameOf(state, b)}`;
      if (b !== null && b === me) return `${who} passed you`;
      return `${who} passed ${nameOf(state, b)}`;
    case "stop": {
      const tyre = tyreName(value);
      return `${who} stopped${tyre ? `, now ${tyre}` : ""}`;
    }
    case "fastest":
      return `Fastest lap: ${who}, ${lapTime(value)}`;
    case "winner":
      return `${who} won the race`;
    case "penalty": {
      // 255: a penalty that isn't a time, such as a drive through.
      const size = known(value) && value > 0 && value < 255 ? `${number(value)} s penalty` : "Penalty";
      return `${size} for ${mine ? "you" : who}`;
    }
    case "warning":
      return "Track-limit warning for you";
    case "retired":
      return mine ? "You are out" : `${who} is out`;
    case "lap": {
      const lap = laps.find((l) => l.ms === value);
      return `${lap?.lap ? `Lap ${lap.lap}` : "Your lap"}: ${lapTime(value)}`;
    }
    default:
      return null;
  }
}

/** How long ago, as "1:09". "" when the time of the drive isn't known. */
export function ago(now_t: number | null | undefined, t: number | null): string {
  if (!known(now_t) || !known(t)) return "";
  const s = Math.max(0, Math.floor(now_t - t));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** A lap time that is still running: "1:39.2". */
export function momentTime(ms: number | null | undefined): string {
  if (!known(ms) || ms < 0) return MISSING;
  const tenths = Math.floor(ms / 100);
  const rest = ((tenths % 600) / 10).toFixed(1).padStart(4, "0");
  return `${Math.floor(tenths / 600)}:${rest}`;
}

/** What the gap is against (R7.2). */
export function gapTitle(state: LiveState, view: "drive" | "all"): string {
  const from = state.race?.reference?.from;
  if (!from) {
    return view === "drive" && state.race && !state.race.reference
      ? "No best lap yet"
      : "Gap to best lap";
  }
  const own = /^lap (\d+) of this drive$/.exec(from);
  if (!own) return `Gap to ${from}`;
  return view === "drive" ? `Gap to your best lap, ${own[1]}` : `Gap to lap ${own[1]}, your best`;
}

/** The sentence for what the server says is wrong. */
export function problemWords(
  state: StateMessage | null | undefined,
  status: Status,
): { title: string; text: string } | null {
  switch (state?.problem) {
    case "port":
      return {
        title: "The page can't receive the data",
        text: `Another program has ${known(state.port) ? `port ${state.port}` : "its port"}. Close it and start the library again.`,
      };
    case "live_service":
      return {
        title: "The live service isn't running",
        text: `Close and open the recorder window.${status === "silent" ? " These are the last values." : ""}`,
      };
    case "recorder":
      return { title: "The recorder window was closed", text: "These are the last values of the drive." };
    case "unsupported":
      return { title: "This game isn't supported yet", text: "The page can't read what it sends." };
    case "assetto_corsa":
      return { title: "Assetto Corsa is being recorded", text: "The live page doesn't support it yet." };
    case "incomplete":
      return { title: "The laps before aren't complete", text: "Part of the recording couldn't be read." };
    case "error":
      return { title: "The data can't be read right now", text: "The values may be old." };
    default:
      return null;
  }
}

/** The sectors to show: this lap's, and the last lap's at the start of the next one. */
export function sectorsShown(state: LiveState): (number | null)[] {
  const fast = state.fast;
  if (!fast || !known(fast.sector)) return [null, null, null];
  if (fast.sector === 0 && known(fast.dist) && fast.dist < LAST_SECTORS_M) {
    const last = state.laps?.find((l) => l.lap === (fast.lap ?? 0) - 1);
    if (last) return [last.s1, last.s2, last.s3];
  }
  return [fast.sector >= 1 ? fast.s1 : null, fast.sector >= 2 ? fast.s2 : null, null];
}

export interface Stint {
  /** Where it starts and ends on the race bar: lap n lies from n to n + 1. */
  from: number;
  to: number;
  tyre: number | null;
}

/** The tyres of the race so far; the last one runs up to the current lap. */
export function stints(
  laps: readonly LiveLap[] | null,
  lap: number,
  tyre: number | null,
): Stint[] {
  const found: Stint[] = [];
  let from = 1;
  for (const stop of (laps ?? []).filter((l) => l.stop === true && l.lap < lap)) {
    found.push({ from, to: stop.lap + 1, tyre: stop.tyre });
    from = stop.lap + 1;
  }
  found.push({ from, to: Math.max(from, lap), tyre });
  return found;
}

export function setTitle(set: TyreSet): string {
  const wear = !known(set.wear) ? "" : set.wear === 0 ? " new" : ` ${number(set.wear)} % worn`;
  return `${tyreName(set.type) ?? "Tyre"}${wear}${set.count > 1 ? ` ×${set.count}` : ""}`;
}

export function setNote(set: TyreSet): string {
  const laps = known(set.laps) ? `${set.laps} ${set.laps === 1 ? "lap" : "laps"}` : "laps not known";
  if (!known(set.faster_s)) return laps;
  if (Math.abs(set.faster_s) < 0.05) return `${laps}, as fast as now`;
  return `${laps}, ${number(Math.abs(set.faster_s), 1)} s a lap ${set.faster_s > 0 ? "faster" : "slower"}`;
}

/** What stands beside a lap in the list: "best", or why it doesn't count. */
export function lapNote(lap: LiveLap, best: boolean): string {
  if (best) return "best";
  if (lap.counts !== false) return "";
  if (lap.why_not === "invalidated") return "track limits";
  return exclusion(lap.why_not).toLowerCase() || "doesn't count";
}

/** True on a lap in or out of the pits of a race: its time says nothing. */
export function stopOfLap(state: LiveState): boolean {
  const fast = state.fast;
  if (!fast || !isRace(state)) return false;
  if ((fast.pit ?? 0) > 0 || ["pit", "in_lap", "out_lap"].includes(fast.why_not ?? "")) return true;
  return !!state.laps?.some((l) => l.stop === true && l.lap === (fast.lap ?? 0) - 1);
}

const SHORT_NAMES: Record<string, string> = {
  "type of session": "session",
  "car type": "car",
  "fuel at the start": "fuel",
  "AI difficulty": "AI",
};
/** As many letters as one line beside the big gap takes. */
const SHORT_LETTERS = 34;

/** "Differs: tyre, fuel +2 more": what differs from the lap of the gap, by name only. */
export function differsShort(differs: readonly string[] | null): string {
  if (!differs?.length) return "";
  const names = differs.map((d) => {
    const name = d.split(":")[0];
    return SHORT_NAMES[name] ?? name;
  });
  let line = `Differs: ${names[0]}`;
  let shown = 1;
  while (shown < names.length) {
    const more = `${line}, ${names[shown]}`;
    const rest = names.length - shown - 1;
    if (more.length + (rest ? 8 : 0) > SHORT_LETTERS) break;
    line = more;
    shown += 1;
  }
  return shown < names.length ? `${line} +${names.length - shown} more` : line;
}
