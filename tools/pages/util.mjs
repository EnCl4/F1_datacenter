// What every part needs: ending what was started, the report, and writing values as the
// pages should. The writing is done here again on purpose: a check that used the page's
// own format.ts could not find a mistake in it.
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

export const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));

// --- ending ------------------------------------------------------------------------------

const enders = [];
/** `fn` must be synchronous: it also runs when the tool is stopped with Ctrl+C. */
export const atEnd = (fn) => enders.push(fn);
export function endAll() {
  for (const fn of enders.splice(0).reverse()) {
    try {
      fn();
    } catch (error) {
      console.error(`while ending: ${error.message}`);
    }
  }
}
for (const signal of ["SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK"]) {
  process.on(signal, () => {
    endAll();
    process.exit(130);
  });
}
process.on("exit", endAll);

/** End a process this tool started, with its children. */
export function killTree(child) {
  if (child.exitCode !== null || child.signalCode !== null) return;
  try {
    if (process.platform === "win32") {
      execFileSync("taskkill", ["/PID", String(child.pid), "/T", "/F"], { stdio: "ignore" });
    } else child.kill("SIGKILL");
  } catch {}
}

/** A new temporary folder that is removed at the end. */
export function tempFolder(prefix) {
  const folder = mkdtempSync(join(tmpdir(), prefix));
  atEnd(() => rmSync(folder, { recursive: true, force: true, maxRetries: 20, retryDelay: 150 }));
  return folder;
}

// --- the report --------------------------------------------------------------------------

export class Failed extends Error {}
export class NotRun extends Error {}
export const fail = (values) => {
  throw new Failed(values);
};
export const notRun = (why) => {
  throw new NotRun(why);
};
export const same = (got, want, what) => {
  const [a, b] = [JSON.stringify(got), JSON.stringify(want)];
  if (a !== b) fail(`${what}: shows ${short(a)}, expected ${short(b)}`);
};
export const must = (condition, values) => condition || fail(values);
const short = (text) => (String(text).length > 300 ? `${String(text).slice(0, 300)}…` : String(text));

export class Report {
  constructor(only) {
    this.only = only?.toLowerCase();
    this.counts = { ok: 0, FAILED: 0, "not run": 0 };
    this.lines = [];
  }

  wanted(...texts) {
    return !this.only || texts.join(" ").toLowerCase().includes(this.only);
  }

  line(state, requirement, what, values = [], note = "") {
    this.counts[state]++;
    const head = `${state.padEnd(8)}${requirement.padEnd(12)}${what}${note ? ` (${note})` : ""}`;
    const rest = [values].flat().filter(Boolean).map((v) => `${" ".repeat(20)}${v}`);
    this.lines.push(head, ...rest);
    console.log([head, ...rest.slice(0, 8)].join("\n"));
    if (rest.length > 8) console.log(`${" ".repeat(20)}… ${rest.length - 8} more in report.txt`);
  }

  /** One check. `fn` may return a note; it fails by throwing. */
  async check(requirement, what, fn) {
    if (!this.wanted(requirement, what)) return;
    try {
      const note = await fn();
      this.line("ok", requirement, what, [], note ?? "");
    } catch (error) {
      if (error instanceof NotRun) this.line("not run", requirement, what, [], error.message);
      else {
        const stack = error instanceof Failed ? "" : (error.stack ?? "").split("\n")[1]?.trim();
        this.line("FAILED", requirement, what, [error.message.slice(0, 600), stack]);
      }
    }
  }

  finish(out) {
    const c = this.counts;
    const text = `${c.ok} ok, ${c.FAILED} FAILED, ${c["not run"]} not run`;
    console.log(text);
    mkdirSync(out, { recursive: true });
    writeFileSync(join(out, "report.txt"), [...this.lines, text, ""].join("\n"), "utf8");
    console.log(`full report and pictures: ${out}`);
    return c.FAILED ? 1 : 0;
  }
}

// --- writing values ----------------------------------------------------------------------

const two = (n) => String(n).padStart(2, "0");
export function lapTime(ms) {
  if (ms == null || ms <= 0) return "–";
  const all = Math.round(ms);
  return `${Math.floor(all / 60000)}:${two(Math.floor(all / 1000) % 60)}.${String(all % 1000).padStart(3, "0")}`;
}
const dated = (options) => {
  const style = new Intl.DateTimeFormat("en-GB", options);
  return (iso) => style.format(new Date(iso));
};
export const dayShort = dated({ day: "numeric", month: "short" });
export const dayMonth = dated({ day: "numeric", month: "long" });
export const dayLong = dated({ day: "numeric", month: "long", year: "numeric" });
export const monthName = (month) => dated({ month: "long", year: "numeric" })(`${month}-15T12:00:00`);
export const clock = (iso) => `${two(new Date(iso).getHours())}:${two(new Date(iso).getMinutes())}`;
export const localDay = (iso) => {
  const d = new Date(iso);
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
};
export const localMonth = (iso) => localDay(iso).slice(0, 7);
export function minutes(seconds) {
  if (seconds < 60) return "less than 1 min";
  const all = Math.round(seconds / 60);
  return all < 60 ? `${all} min` : `${Math.floor(all / 60)} h ${all % 60} min`;
}
export const gameName = (game) => (game === "assetto_corsa" ? "Assetto Corsa" : "F1 23");
export const gameOf = (d) => d.game ?? "f1_23";
export const plural = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;
export const sessionType = (name) =>
  ({ "Time Trial": "Time trial", OSQ: "One-shot qualifying", "Short Q": "Short qualifying", "Short P": "Short practice" })[name] ?? name;
/** A difference of times with its sign, in seconds: "+0.34", "−0.20". */
export function signedSeconds(ms, digits) {
  const size = Math.abs(ms / 1000);
  const sign = size < 0.5 * 10 ** -digits ? "±" : ms > 0 ? "+" : "−";
  return sign + size.toFixed(digits);
}
export const zoneDiff = (ms) => (ms == null ? "–" : Math.abs(ms) < 30 ? "equal" : signedSeconds(ms, 2));
