/**
 * The page's address (design 4.6): the only place that says which page, drive and lap are
 * shown, so that reload, "back" and the summary after a drive work.
 *
 *   #/?game=…   #/drive/<uid>   #/lap/<uid>/<lap>?…   #/car/<uid>/<lap>?…   #/race/<uid>?…   #/month/2026-12
 *   #/live?view=drive|all
 *
 * Changing page, drive, lap or month adds a step to the browser's history. Changing
 * anything after "?" replaces the current one. No JSX here: `npm test` loads this file.
 */
import { useMemo, useSyncExternalStore } from "react";

export type Page = "home" | "drive" | "lap" | "car" | "race" | "month" | "live";

/** Everything that can stand after "?". */
export const PARAMS = ["view", "against", "zone", "from", "to", "rival", "show", "game"] as const;
export type Param = (typeof PARAMS)[number];
export type Params = Partial<Record<Param, string>>;
/** A value sets the parameter, `null` removes it, a parameter not named is left alone. */
export type ParamChanges = Partial<Record<Param, string | number | null>>;

export interface Address {
  page: Page;
  /** The drive's `session_uid`. Text: it is larger than a JavaScript number holds. */
  drive: string | null;
  /** Only on Lap and Car. `null`: the page shows its default lap. */
  lap: number | null;
  /** Only on Month, as "2026-12". */
  month: string | null;
  params: Params;
}

/** Where to go. What isn't given stays, as far as it still means something there. */
export interface Target {
  page?: Page;
  drive?: string | null;
  lap?: number | null;
  month?: string | null;
  params?: ParamChanges;
}

const WITH_DRIVE: readonly Page[] = ["drive", "lap", "car", "race"];
const WITH_LAP: readonly Page[] = ["lap", "car"];
/** How things are looked at. They stay when another drive is chosen on the same page. */
const KEPT_FOR_ANOTHER_DRIVE: readonly Param[] = ["view", "show"];

export function parseAddress(hash: string): Address {
  const text = hash.replace(/^#\/?/, "");
  const cut = text.indexOf("?");
  const [head = "", first = "", second = ""] = (cut < 0 ? text : text.slice(0, cut)).split("/");
  const page = [...WITH_DRIVE, "month" as const, "live" as const].find((p) => p === head) ?? "home";

  const query = new URLSearchParams(cut < 0 ? "" : text.slice(cut + 1));
  const params: Params = {};
  for (const name of PARAMS) {
    const value = query.get(name);
    if (value !== null) params[name] = value;
  }

  return {
    page,
    drive: WITH_DRIVE.includes(page) && /^\d+$/.test(first) ? first : null,
    lap: WITH_LAP.includes(page) && /^[1-9]\d*$/.test(second) ? Number(second) : null,
    month: page === "month" && /^\d{4}-(0[1-9]|1[0-2])$/.test(first) ? first : null,
    params,
  };
}

function pathOf({ page, drive, lap, month }: Address): string {
  if (page === "home") return "#/";
  if (page === "live") return "#/live";
  if (page === "month") return month ? `#/month/${month}` : "#/month";
  if (!drive) return `#/${page}`;
  return WITH_LAP.includes(page) && lap ? `#/${page}/${drive}/${lap}` : `#/${page}/${drive}`;
}

export function formatAddress(address: Address): string {
  const query = PARAMS.flatMap((name) => {
    const value = address.params[name];
    // ":" stays readable: it separates the drive and the lap of `against`.
    return value === undefined ? [] : [`${name}=${encodeURIComponent(value).replace(/%3A/g, ":")}`];
  });
  return pathOf(address) + (query.length ? `?${query.join("&")}` : "");
}

/** The address after going somewhere, and whether that is a new step in the history. */
export function nextAddress(current: Address, to: Target): { address: Address; push: boolean } {
  const page = to.page ?? current.page;
  const drive = to.drive !== undefined ? to.drive : current.drive;
  const samePage = page === current.page;
  const sameDrive = drive === current.drive;

  const params: Params = {};
  if (samePage) {
    for (const name of sameDrive ? PARAMS : KEPT_FOR_ANOTHER_DRIVE) {
      if (current.params[name] !== undefined) params[name] = current.params[name];
    }
  }
  for (const [name, value] of Object.entries(to.params ?? {}) as [Param, string | number | null][]) {
    if (value === null) delete params[name];
    else params[name] = String(value);
  }

  const address: Address = {
    page,
    drive: WITH_DRIVE.includes(page) ? drive : null,
    lap: !WITH_LAP.includes(page)
      ? null
      : to.lap !== undefined
        ? to.lap
        : samePage && sameDrive
          ? current.lap
          : null,
    month: page !== "month" ? null : to.month !== undefined ? to.month : current.month,
    params,
  };
  return { address, push: pathOf(address) !== pathOf(current) };
}

/** A lap written as "<uid>:<lap>", as `against` holds it. */
export function parseLapRef(
  text: string | undefined,
): { session_uid: string; lap_number: number } | null {
  const found = /^(\d+):(\d+)$/.exec(text ?? "");
  return found ? { session_uid: found[1], lap_number: Number(found[2]) } : null;
}

// --- the browser ------------------------------------------------------------------------

/*
 * Home and Month have no drive in their address. The chosen drive is kept with the history
 * step (so reload and "back" find it) and here, for steps made by a plain link.
 */
let lastDrive: string | null = null;
/* What is shown while nothing was chosen. It isn't kept: a newer drive takes its place. */
let shownDrive: string | null = null;
const listeners = new Set<() => void>();

/* The game chosen on Home. The links to Home don't name it, so it is kept here. */
let lastGame: string | null = null;

export const rememberedGame = (): string | null => lastGame;

export function rememberGame(game: string): void {
  lastGame = game;
}

const stateDrive = (): string | null =>
  (window.history.state as { drive?: string } | null)?.drive ?? null;

/** The drive chosen last, or `null` if none was yet. */
export function rememberedDrive(): string | null {
  return parseAddress(window.location.hash).drive ?? stateDrive() ?? lastDrive;
}

function write(hash: string, drive: string | null, push: boolean): void {
  lastDrive = drive ?? lastDrive;
  window.history[push ? "pushState" : "replaceState"]({ drive: lastDrive }, "", hash);
  for (const listener of listeners) listener();
}

/** The shell says which drive it shows while none was chosen, for `go` to lead there. */
export function showsDrive(drive: string): void {
  shownDrive = drive;
}

/** Keep `drive` as the chosen one without changing what the address shows. */
export function rememberDrive(drive: string): void {
  if (drive !== lastDrive || drive !== stateDrive()) {
    lastDrive = drive;
    window.history.replaceState({ drive }, "", window.location.hash || "#/");
  }
}

/** Show another page, drive, lap or parameter. See the rules at the top of this file. */
export function go(to: Target): void {
  const now = parseAddress(window.location.hash);
  const chosen = rememberedDrive();
  // From Home or Month, "the same drive" is the chosen one.
  const { address, push } = nextAddress({ ...now, drive: chosen ?? shownDrive }, to);
  const hash = formatAddress(address);
  const drive = address.drive ?? (to.drive !== undefined ? to.drive : chosen);
  const newPage = address.page !== now.page;
  if (hash !== window.location.hash || drive !== chosen) {
    write(hash, drive, push && hash !== window.location.hash);
  }
  if (newPage) window.scrollTo(0, 0);
}

/** Put this address in place of the current one: for an address that can't be shown. */
export function replaceAddress(address: Address): void {
  write(formatAddress(address), address.drive, false);
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  window.addEventListener("popstate", listener);
  window.addEventListener("hashchange", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("popstate", listener);
    window.removeEventListener("hashchange", listener);
  };
}

/** The address now. The component is drawn again when it changes. */
export function useAddress(): Address {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash);
  return useMemo(() => parseAddress(hash), [hash]);
}
