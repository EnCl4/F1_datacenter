// The library the pages are checked on: that it is a copy, its server, what its answers
// say, and the second copy on which drives are deleted.
import { spawn } from "node:child_process";
import { cpSync, existsSync, lstatSync, mkdirSync, readdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join, relative, isAbsolute } from "node:path";
import { atEnd, killTree, sleep, tempFolder } from "./util.mjs";

const REAL = "C:/F1Data";
const PYTHON = process.env.RDC_PYTHON ?? "python";

const real = (path) => (existsSync(path) ? realpathSync.native(path) : path);
const inside = (folder, path) => {
  const way = relative(real(folder).toLowerCase(), real(path).toLowerCase());
  return way === "" || (!way.startsWith("..") && !isAbsolute(way));
};

/**
 * `data` is taken for a copy only if it, its raw/ and its derived/ folders all really are
 * (after following links) inside the temporary folder of this user, none of them is the
 * real library, inside it or around it, and no session folder is a link.
 */
export function checkCopy(data) {
  if (!existsSync(join(data, "derived", "sessions"))) return `${data} has no derived/sessions folder`;
  const sessions = join(data, "derived", "sessions");
  const places = [data, join(data, "raw"), join(data, "derived"), sessions];
  for (const place of places) {
    if (inside(REAL, place) || inside(place, REAL)) return `${real(place)} is or holds the real library (${REAL})`;
    if (!inside(tmpdir(), place)) {
      return `${real(place)} is not clearly a copy: a copy must lie in the temporary folder ${real(tmpdir())}`;
    }
  }
  const link = readdirSync(sessions).find((name) => lstatSync(join(sessions, name)).isSymbolicLink());
  return link ? `derived/sessions/${link} is a link to another place` : null;
}

const freePort = () =>
  new Promise((ok) => {
    const server = createServer();
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      server.close(() => ok(port));
    });
  });

/** `rdc serve` with the code of `app` (its src/ and frontend/dist) on the library `data`. */
export async function serve(app, data) {
  const port = await freePort();
  const child = spawn(PYTHON, ["-m", "rdc.cli.main", "serve", "--data-dir", data, "--port", String(port)], {
    env: { ...process.env, PYTHONPATH: join(app, "src"), PYTHONUNBUFFERED: "1" },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let log = "";
  for (const stream of [child.stdout, child.stderr]) {
    stream.on("data", (part) => (log = (log + `[${new Date().toISOString()}] ${part}`).slice(-200_000)));
  }
  const stop = () => killTree(child);
  atEnd(stop);
  const url = `http://127.0.0.1:${port}/`;
  const api = reader(url);
  for (const end = Date.now() + 60_000; ; await sleep(100)) {
    if (child.exitCode !== null) throw new Error(`the library ended with code ${child.exitCode}: ${log.slice(-1500)}`);
    try {
      const health = await api("health");
      // Never go on with another program's library.
      if (real(health.data_dir).toLowerCase() !== real(data).toLowerCase()) {
        throw new Error(`the server at ${url} serves ${health.data_dir}, not ${data}`);
      }
      break;
    } catch (error) {
      if (Date.now() > end || /serves/.test(error.message)) throw error;
    }
  }
  return { url, data, api, log: () => log, stop };
}

/** `api("sessions/…")` -> the answer's body; throws with the server's text otherwise. */
export function reader(url) {
  const kept = new Map();
  const ask = async (path) => {
    const response = await fetch(new URL(`api/${path}`, url), { signal: AbortSignal.timeout(20_000) });
    const body = await response.json();
    if (!response.ok) {
      throw Object.assign(new Error(`${path} answered ${response.status}: ${body.error?.message}`), {
        status: response.status, code: body.error?.code,
      });
    }
    return body;
  };
  /** The same, asked once: for expected values that don't change. */
  ask.once = (path) => {
    if (!kept.has(path)) kept.set(path, ask(path));
    return kept.get(path);
  };
  return ask;
}

/** The list of drives, and the drives the checks are made on, chosen by what they are. */
export async function drivesOf(api) {
  const all = (await api("sessions?limit=5000")).items; // newest first
  const full = all.filter((d) => d.num_full_laps > 0);
  const most = (list, value) => list.reduce((a, b) => (!a || value(b) > value(a) ? b : a), null);
  const races = full.filter((d) => d.session_category === "race");
  const trials = full.filter((d) => d.session_category === "time_trial");
  const pick = {
    longest: most(full, (d) => d.num_full_laps),
    race: most(races, (d) => d.num_full_laps),
    trial: most(trials, (d) => d.num_full_laps),
    few: full.find((d) => d.num_full_laps < 3),
    threeLaps: full.find((d) => d.num_full_laps === 3 && d.num_counting_laps === 0) ?? full.find((d) => d.num_full_laps === 3),
    noCounting: full.find((d) => d.num_counting_laps === 0),
    empty: all.find((d) => d.num_full_laps === 0),
    emptyRace: all.find((d) => d.num_full_laps === 0 && d.session_category === "race"),
  };
  // A drive with more than one setup, if the library has one.
  const setups = await api("setups").catch(() => ({ items: [] }));
  const runs = new Map();
  for (const item of setups.items) runs.set(item.session_uid, (runs.get(item.session_uid) ?? 0) + 1);
  pick.twoSetups = full.find((d) => runs.get(d.session_uid) > 1);
  // Only F1 23 has setups, so only its drives can be without one.
  pick.noSetup = full.find((d) => (d.game ?? "f1_23") === "f1_23" && !runs.has(d.session_uid));
  // A race that was recorded only in part.
  for (const race of races) {
    const data = await api.once(`sessions/${race.session_uid}/race`).catch(() => null);
    if (data && !data.finished && data.laps_recorded > 10) {
      pick.partRace = race;
      break;
    }
  }
  return { all, full, ...pick };
}

/** A copy of the library's session files with a small stand-in for each recording. */
export function temporaryCopy(data, drives) {
  const copy = tempFolder("rdc-delete-");
  mkdirSync(join(copy, "raw"));
  cpSync(join(data, "derived"), join(copy, "derived"), { recursive: true });
  const library = {
    data: copy,
    raw: (drive) => join(copy, "raw", `${drive.recording_id}.f1raw`),
    session: (drive) => join(copy, "derived", "sessions", drive.session_uid),
    standIn(drive) {
      writeFileSync(library.raw(drive), `stand-in for ${drive.recording_id}\n`);
    },
    /** Put a deleted drive back. */
    restore(drive) {
      cpSync(join(data, "derived", "sessions", drive.session_uid), library.session(drive), { recursive: true });
      library.standIn(drive);
    },
    present: (drive) => existsSync(library.session(drive)) && existsSync(library.raw(drive)),
    gone: (drive) => !existsSync(library.session(drive)) && !existsSync(library.raw(drive)),
  };
  for (const drive of drives) library.standIn(drive);
  return library;
}

/** A small Python program that holds or changes something in the temporary copy. */
export async function python(app, code, ...args) {
  const child = spawn(PYTHON, ["-c", code, ...args], {
    env: { ...process.env, PYTHONPATH: join(app, "src") }, stdio: ["pipe", "pipe", "pipe"],
  });
  atEnd(() => killTree(child));
  let out = "";
  let err = "";
  child.stdout.on("data", (part) => (out += part));
  child.stderr.on("data", (part) => (err += part));
  const ended = new Promise((ok) => child.on("exit", ok));
  for (const end = Date.now() + 20_000; !out.includes("ready"); await sleep(50)) {
    if (child.exitCode !== null) throw new Error(`python: ${err.slice(-500)}`);
    if (Date.now() > end) throw new Error("python did not get ready");
  }
  return {
    /** Let it end by closing its input. */
    async release() {
      child.stdin.end();
      await ended;
    },
  };
}

export const pageIsNew = (html) => html.includes("rdc-theme");
export const readText = (path) => readFileSync(path, "utf8");
