/**
 * The warnings, most important first (design 5.5).
 *
 * Each starts and ends at different limits, so the class remembers which ones are on. The
 * time comes in from outside. No JSX here: `npm test` loads this file.
 */
import { metres, number } from "../format.ts";
import { plannedTyre, type Plan } from "./plan.ts";
import {
  carName,
  DriveClock,
  DriveWatch,
  isRace,
  known,
  safetyCarOut,
  worstWheel,
  type LiveState,
} from "./types.ts";

export type WarningIcon = "sc" | "flag" | "warn" | "tyre" | "rain" | "hot" | "car";

export interface Warning {
  id: string;
  icon: WarningIcon;
  title: string;
  /** "" when the title says it all. */
  detail: string;
}

/** "Fuel: 0.6 laps short" */
export const warningText = (w: Warning): string => (w.detail ? `${w.title}: ${w.detail}` : w.title);

const YELLOW_FROM_M = 1000;
const YELLOW_UNTIL_M = 1100;
const DAMAGE_POINTS = 5;
const DAMAGE_WITHIN_MS = 10_000;
const SHOWN_MS = 20_000;
const RAIN_WITHIN_MIN = 30;
const FUEL_FROM = -0.1;
const FUEL_UNTIL = 0.1;
const HOT_FROM_C = 10;
const HOT_UNTIL_C = 7;
const HOT_AFTER_MS = 5_000;
const WORN_FROM = 70;
const CLOSE_FROM_S = 1.2;
const CLOSE_UNTIL_S = 1.5;
const CLOSER_BY_S = 0.15;
const CUTS_PER_PENALTY = 3;

const MINUTE = 60_000;
/** Differences such as 137 − 127 are compared with limits; this takes their last digits. */
const DUST = 1e-9;
const isWet = (weather: number) => weather >= 3;

const PARTS: Record<string, string> = {
  front_left_wing: "front wing left",
  front_right_wing: "front wing right",
  rear_wing: "rear wing",
  gear_box: "gearbox",
  sidepod: "sidepods",
};

/** "front_left_wing_damage" -> "front wing left" */
export function partName(key: string): string {
  const part = key.replace(/^damage_|_damage$/g, "");
  return PARTS[part] ?? part.replaceAll("_", " ");
}

interface Memory {
  yellow: boolean;
  /** Every part's values of the last 10 s. */
  parts: Map<string, { at: number; value: number }[]>;
  hits: Map<string, { at: number; least: number }>;
  penalty_s: number | null;
  penalty: { at: number; seconds: number } | null;
  /** When the weather changes, on the drive's clock. */
  rain: { wet: boolean; at: number } | null;
  fuel: boolean;
  hot_since: number | null;
  hot: boolean;
  worn: boolean;
  past: boolean;
  tyre: number | null;
  tyre_age: number | null;
  close: number | null;
}

const fresh = (): Memory => ({
  yellow: false,
  parts: new Map(),
  hits: new Map(),
  penalty_s: null,
  penalty: null,
  rain: null,
  fuel: false,
  hot_since: null,
  hot: false,
  worn: false,
  past: false,
  tyre: null,
  tyre_age: null,
  close: null,
});

/** One for as long as the page is open; `update` with every message. */
export class Warnings {
  private readonly clock = new DriveClock();
  private readonly watch = new DriveWatch();
  private m = fresh();

  update(state: LiveState, now_ms: number, plan: Plan | null = null): Warning[] {
    const now = this.clock.tick(state, now_ms);
    if (this.watch.changed(state)) this.m = fresh();
    const status = state.state?.state;
    if (!state.drive || status === "waiting" || status === "no_recorder") return [];
    return [
      this.safetyCar(state),
      this.yellow(state),
      this.damage(state, now),
      this.penalty(state, now),
      this.stopNow(state, plan),
      this.rain(state, now),
      this.stopNext(state, plan),
      this.fuel(state),
      this.engine(state, now),
      this.tyres(state),
      this.behind(state),
      this.lap(state),
      this.cuts(state),
    ].filter((w) => w !== null);
  }

  private safetyCar(state: LiveState): Warning | null {
    if (!safetyCarOut(state)) return null;
    const title = state.race?.safety_car === 2 ? "Virtual safety car" : "Safety car";
    return { id: "safety_car", icon: "sc", title, detail: "no overtaking" };
  }

  private yellow(state: LiveState): Warning | null {
    const m = state.race?.yellow_m;
    this.m.yellow = known(m) && m <= (this.m.yellow ? YELLOW_UNTIL_M : YELLOW_FROM_M);
    if (!this.m.yellow || !known(m)) return null;
    // In steps of 10 m, so that it can be read.
    const detail = m <= 0 ? "here" : `${metres(Math.max(10, Math.round(m / 10) * 10))} ahead`;
    return { id: "yellow", icon: "flag", title: "Yellow flag", detail };
  }

  private damage(state: LiveState, now: number): Warning | null {
    const { parts, hits } = this.m;
    let worst: { part: string; value: number } | null = null;
    for (const [part, value] of Object.entries(state.car?.damage ?? {})) {
      if (!known(value)) continue;
      const before = (parts.get(part) ?? []).filter((v) => now - v.at <= DAMAGE_WITHIN_MS);
      const least = Math.min(...before.map((v) => v.value), value);
      if (value - least >= DAMAGE_POINTS) {
        hits.set(part, { at: now, least: least + DAMAGE_POINTS });
        // Only what comes on top of this is new damage again.
        before.length = 0;
      }
      before.push({ at: now, value });
      parts.set(part, before);
      const hit = hits.get(part);
      // Repaired, or over.
      if (hit && (now - hit.at >= SHOWN_MS || value < hit.least)) hits.delete(part);
      if (hits.has(part) && (!worst || value > worst.value)) worst = { part, value };
    }
    if (!worst) return null;
    const detail = `${partName(worst.part)} ${number(worst.value)} %`;
    return { id: "damage", icon: "warn", title: "New damage", detail };
  }

  private penalty(state: LiveState, now: number): Warning | null {
    const total = state.race?.penalty_s;
    if (known(total)) {
      const more = this.m.penalty_s === null ? 0 : total - this.m.penalty_s;
      if (more > 0) this.m.penalty = { at: now, seconds: more };
      this.m.penalty_s = total;
    }
    const given = this.m.penalty;
    if (!given || now - given.at >= SHOWN_MS) return null;
    return { id: "penalty", icon: "warn", title: "Penalty", detail: `${number(given.seconds)} s` };
  }

  private stopNow(state: LiveState, plan: Plan | null): Warning | null {
    if (!isRace(state)) return null;
    const { lap, pit } = state.fast ?? {};
    if (known(pit) && pit > 0) {
      const limiter = state.car?.limiter ?? null;
      const detail = limiter === null ? "" : `limiter ${limiter ? "on" : "off"}`;
      return { id: "in_pits", icon: "tyre", title: "In the pits", detail };
    }
    if (!plan || !known(lap) || plan.lap > lap) return null;
    return plan.lap === lap
      ? { id: "stop_now", icon: "tyre", title: "Stop this lap", detail: plannedTyre(plan) ?? "" }
      : { id: "stop_passed", icon: "tyre", title: "Planned lap passed", detail: `lap ${plan.lap}` };
  }

  private stopNext(state: LiveState, plan: Plan | null): Warning | null {
    const { lap, pit } = state.fast ?? {};
    if (!isRace(state) || !plan || !known(lap) || (known(pit) && pit > 0)) return null;
    if (plan.lap !== lap + 1) return null;
    return { id: "stop_next", icon: "tyre", title: "Stop next lap", detail: plannedTyre(plan) ?? "" };
  }

  private rain(state: LiveState, now: number): Warning | null {
    const weather = state.race?.weather;
    const samples = state.race?.forecast;
    if (!known(weather) || !samples) return null;
    const wet = isWet(weather);
    let same_until = 0;
    let change: number | null = null;
    for (const s of [...samples].sort((a, b) => a.min - b.min)) {
      if (s.min <= 0 || !known(s.weather)) continue;
      if (isWet(s.weather) !== wet) {
        change = s.min;
        break;
      }
      same_until = s.min;
    }
    if (change === null || change > RAIN_WITHIN_MIN) {
      this.m.rain = null;
      return null;
    }
    const old = this.m.rain?.wet === !wet ? this.m.rain.at : Infinity;
    // Counted down, but never past what the game's own steps say.
    const at = Math.max(now + same_until * MINUTE, Math.min(old, now + change * MINUTE));
    this.m.rain = { wet: !wet, at };
    const minutes = Math.max(1, Math.round((at - now) / MINUTE));
    const what = wet ? "dry" : "rain";
    const maybe = state.race?.forecast_approx ? `Maybe ${what}` : wet ? "Dry" : "Rain";
    return { id: wet ? "dry" : "rain", icon: "rain", title: `${maybe} in ${minutes} min`, detail: "" };
  }

  private fuel(state: LiveState): Warning | null {
    const laps = state.car?.fuel_laps;
    if (!isRace(state) || !known(laps)) {
      this.m.fuel = false;
      return null;
    }
    this.m.fuel = this.m.fuel ? laps < FUEL_UNTIL : laps <= FUEL_FROM;
    if (!this.m.fuel) return null;
    // Between the two limits it can be just above 0.
    const detail = laps > -0.05 ? "only just enough" : `${number(-laps, 1)} laps short`;
    return { id: "fuel", icon: "warn", title: "Fuel", detail };
  }

  private engine(state: LiveState, now: number): Warning | null {
    const c = state.car?.engine_c;
    const usual = state.drive?.earlier?.engine_c;
    if (!known(c) || !known(usual)) {
      this.m.hot = false;
      this.m.hot_since = null;
      return null;
    }
    const above = c - usual + DUST;
    if (above >= HOT_FROM_C) {
      this.m.hot_since ??= now;
      if (now - this.m.hot_since >= HOT_AFTER_MS) this.m.hot = true;
    } else {
      this.m.hot_since = null;
      if (above < HOT_UNTIL_C) this.m.hot = false;
    }
    if (!this.m.hot) return null;
    const detail = `${number(c)} °C, usually ${number(usual)}`;
    return { id: "engine", icon: "hot", title: "Engine hot", detail };
  }

  private tyres(state: LiveState): Warning | null {
    const car = state.car;
    if (!car) return null;
    const fitted =
      (known(car.tyre) && known(this.m.tyre) && car.tyre !== this.m.tyre) ||
      (known(car.tyre_age) && known(this.m.tyre_age) && car.tyre_age < this.m.tyre_age);
    if (fitted) this.m.worn = this.m.past = false;
    this.m.tyre = car.tyre ?? this.m.tyre;
    this.m.tyre_age = car.tyre_age ?? this.m.tyre_age;
    const worst = worstWheel(car.tyres.map((w) => w.wear));
    if (known(worst) && worst >= WORN_FROM) this.m.worn = true;
    if (isRace(state) && known(car.tyre_laps) && car.tyre_laps <= 0) this.m.past = true;
    if (this.m.worn && known(worst)) {
      return { id: "tyres_worn", icon: "tyre", title: "Tyres worn", detail: `${number(worst)} %` };
    }
    if (!this.m.past) return null;
    const detail = known(car.tyre_age) ? `${number(car.tyre_age)} laps old` : "";
    return { id: "tyres_past", icon: "tyre", title: "Tyres past their laps", detail };
  }

  private behind(state: LiveState): Warning | null {
    const rival = state.race?.behind;
    const pits =
      (state.fast?.pit ?? 0) > 0 || (rival && (state.fast?.cars[rival.car]?.[3] ?? 0) > 0);
    if (!isRace(state) || !rival || !known(rival.gap) || pits) {
      this.m.close = null;
      return null;
    }
    const gap = Math.abs(rival.gap);
    if (this.m.close === rival.car) {
      if (gap > CLOSE_UNTIL_S) this.m.close = null;
    } else {
      const closer = known(rival.change) && rival.change <= -CLOSER_BY_S + DUST;
      this.m.close = gap < CLOSE_FROM_S && closer ? rival.car : null;
    }
    if (this.m.close === null) return null;
    const title = `${carName(state, rival.car) ?? "The car behind"} is close`;
    return { id: "close", icon: "car", title, detail: `${number(gap, 1)} s behind` };
  }

  private lap(state: LiveState): Warning | null {
    // A lap in or out doesn't count either, but that is no mistake.
    if (state.fast?.counts !== false || state.fast.why_not !== "invalidated") return null;
    return { id: "lap", icon: "warn", title: "This lap doesn't count", detail: "track limits" };
  }

  private cuts(state: LiveState): Warning | null {
    const cuts = state.race?.cuts;
    if (!isRace(state) || !known(cuts)) return null;
    if (cuts % CUTS_PER_PENALTY !== CUTS_PER_PENALTY - 1) return null;
    return { id: "cuts", icon: "warn", title: "Track limits", detail: "the next warning gives 3 s" };
  }
}
