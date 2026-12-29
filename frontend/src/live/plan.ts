/**
 * The plan for the next stop, kept in the browser (design 4.4).
 *
 * One per drive, valid until the next stop. No JSX here: `npm test` loads this file.
 */
import { isRace, known, tyreName, type LiveState, type TyreSet } from "./types.ts";

export const PLAN_KEY = "live-plan";

export interface Plan {
  uid: string;
  /** Stops made when it was planned. After the next one it isn't valid any more. */
  stops: number;
  lap: number;
  /** Type, wear and laps left, as `TyreSet.key`. Null while the game gave no sets. */
  set: string | null;
  by: "engineer" | "strategists";
}

export type PlanStorage = Pick<Storage, "getItem" | "setItem" | "removeItem">;

function parsed(text: string | null): Plan | null {
  if (!text) return null;
  try {
    const p = JSON.parse(text) as Partial<Plan> | null;
    const good =
      p !== null &&
      typeof p === "object" &&
      typeof p.uid === "string" &&
      Number.isInteger(p.stops) &&
      Number.isInteger(p.lap) &&
      (p.set === null || typeof p.set === "string") &&
      (p.by === "engineer" || p.by === "strategists");
    return good ? { uid: p.uid!, stops: p.stops!, lap: p.lap!, set: p.set!, by: p.by! } : null;
  } catch {
    return null;
  }
}

/** The drive and the number of stops a plan belongs to. Null: not known, or not a race. */
function stopOf(state: LiveState): { uid: string; stops: number } | null {
  const drive = state.drive;
  if (!drive || !isRace(state) || !known(drive.me)) return null;
  const stops = state.race?.cars[drive.me]?.stops;
  return known(stops) ? { uid: drive.uid, stops } : null;
}

const KINDS = [19, 16, 20, 17, 21, 18, 22, 7, 8, 15];

/** The sets as the page lists them: soft to hard, then rain, the least worn first. */
export function sortedSets(state: LiveState): TyreSet[] {
  const rank = (set: TyreSet) => (KINDS.indexOf(set.type) + KINDS.length + 1) % (KINDS.length + 1);
  return [...(state.race?.sets ?? [])].sort(
    (a, b) => rank(a) - rank(b) || (a.wear ?? 100) - (b.wear ?? 100),
  );
}

/** The planned set as the game gives it now, null when it isn't there any more. */
export const plannedSet = (state: LiveState, plan: Plan | null): TyreSet | null =>
  (plan && state.race?.sets?.find((set) => set.key === plan.set)) ?? null;

/** The type of the planned tyre in words, also when the game's list isn't there. */
export const plannedTyre = (plan: Plan): string | null =>
  plan.set ? tyreName(Number(plan.set.split("|")[0])) : null;

export class PlanBook {
  /** False: the browser refused, so the plan is lost with a reload. The page says so. */
  stored = true;
  private memory: Plan | null = null;
  private readonly storage: () => PlanStorage;

  /** Asking for `localStorage` can throw by itself, so it is asked for each time. */
  constructor(storage: () => PlanStorage = () => globalThis.localStorage) {
    this.storage = storage;
  }

  /** The plan for the next stop, null when there is none for this drive and stop. */
  current(state: LiveState): Plan | null {
    const next = stopOf(state);
    const plan = next && this.read();
    return plan && plan.uid === next.uid && plan.stops === next.stops ? plan : null;
  }

  /**
   * The engineer chooses a lap, a set or both. What isn't chosen stays; at first it is the
   * next lap and the first set of the list.
   */
  choose(state: LiveState, change: { lap?: number; set?: string }): Plan | null {
    const next = stopOf(state);
    const now = state.fast?.lap;
    const total = state.drive?.laps_total;
    if (!next || !known(now) || !known(total)) return null;
    const old = this.current(state);
    let lap = old?.lap ?? now + 1;
    if (change.lap !== undefined || !old) {
      const wanted = known(change.lap) ? Math.round(change.lap) : lap;
      lap = Math.max(now, Math.min(total, wanted));
    }
    const set = change.set ?? old?.set ?? sortedSets(state)[0]?.key ?? null;
    return this.write({ ...next, lap, set, by: "engineer" });
  }

  /** A plan of Strategists. It never replaces one of the engineer for the same stop. */
  offer(plan: Plan): boolean {
    const old = this.read();
    const same = old && old.uid === plan.uid && old.stops === plan.stops;
    if (same && old.by === "engineer" && plan.by !== "engineer") return false;
    this.write(plan);
    return true;
  }

  clear(): void {
    this.memory = null;
    try {
      this.storage().removeItem(PLAN_KEY);
      this.stored = true;
    } catch {
      this.stored = false;
    }
  }

  private read(): Plan | null {
    // After a refusal, the browser may still hold an older plan.
    if (!this.stored) return this.memory;
    try {
      return parsed(this.storage().getItem(PLAN_KEY));
    } catch {
      this.stored = false;
      return this.memory;
    }
  }

  private write(plan: Plan): Plan {
    this.memory = plan;
    try {
      this.storage().setItem(PLAN_KEY, JSON.stringify(plan));
      this.stored = true;
    } catch {
      this.stored = false;
    }
    return plan;
  }
}
