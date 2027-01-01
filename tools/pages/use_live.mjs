// `live`: the live page (feature 010) in an Edge, fed by a server of its own with made-up
// messages. No library and no game are needed.
import { createServer } from "node:http";
import { existsSync, readFileSync } from "node:fs";
import { extname, join } from "node:path";
import { audit } from "./audit.mjs";
import { acChecks } from "./use_live_ac.mjs";
import { atEnd, fail, must, sleep } from "./util.mjs";

// --- the made-up drive -------------------------------------------------------------------

const ME = 4;
const LAPS = 30;
const LENGTH = 5000;
const UID = "made-up-1";
// The car ahead has a long name: it stands at the right edge of the small map.
const NAMES = [
  "ALFA", "BRAVO", "CHARLIE", "MAXIMILIAN FEATHERSTONEHAUGH", "ECHO", "FOXTROT", "GOLF",
  "HOTEL", "INDIA", "JULIETT", "KILO", "LIMA",
];
const SHAPE = Array.from({ length: LENGTH / 8 }, (_, i) => {
  const angle = (i / (LENGTH / 8)) * 2 * Math.PI;
  return [Math.round(900 * Math.cos(angle)), Math.round(600 * Math.sin(angle))];
});
const at = (metre) => SHAPE[Math.floor((((metre % LENGTH) + LENGTH) % LENGTH) / 8) % SHAPE.length];

const STATE = { state: "live", silent_s: null, reading: false, problem: null, port: null };

/** Every message of one moment of a race; `lap` is the one being driven. */
function race(lap = 8, dist = 2000) {
  const done = Array.from({ length: lap - 1 }, (_, i) => ({
    lap: i + 1, ms: 90000 + ((i * 37) % 900), s1: 29800, s2: 30400, s3: 29800, counts: true,
    why_not: null, tyre: 17, age: i, wear: [3 * i, 3 * i, 2 * i, 2 * i], pos: ME + 1, stop: false,
  }));
  return {
    state: { ...STATE },
    drive: {
      uid: UID, kind: "race", track: "Made-up circuit", length_m: LENGTH, laps_total: LAPS, me: ME,
      cars: NAMES.map((name, i) => ({ name, number: i + 1 })), shape: SHAPE,
      earlier: { engine_c: 118, engine_from: "your race here on 9 October", stop_loss_s: null, stop_from: null },
    },
    laps: done,
    race: {
      cars: NAMES.map((_, i) => ({
        pos: i + 1, lap, last_ms: 90000 + i * 100, best_ms: 89000 + i * 90, pace_ms: 90100 + i * 100,
        tyre: 17, age: lap - 1, stops: 0, penalty_s: i === ME ? 3 : 0, out: false,
      })),
      ahead: { car: ME - 1, gap: 1.4, change: -0.3, line: [1.9, 1.7, 1.5, 1.4] },
      behind: { car: ME + 1, gap: 1.5, change: 0.2, line: [1.2, 1.3, 1.5] },
      loss: { s: 22.5, from: "real F1, may be a few seconds off", stops: 0 },
      safety_car: 0, yellow_m: null, yellow_parts: [], weather: 0,
      forecast: [0, 5, 10, 15, 30].map((min) => ({ min, weather: min < 15 ? 0 : 3, rain_pct: 2 * min })),
      forecast_approx: false, air_c: 24, track_c: 33, window: [12, 18], game_rejoin: 8,
      sets: [
        { key: "16|0|14", type: 16, wear: 0, laps: 14, faster_s: 0.9, count: 2 },
        { key: "18|0|35", type: 18, wear: 0, laps: 35, faster_s: -0.4, count: 1 },
        { key: "7|0|30", type: 7, wear: 0, laps: 30, faster_s: -3, count: 2 },
      ],
      cuts: 1, penalty_s: 3,
      reference: { lap_ms: 89000, from: "lap 3 of this drive", differs: ["fuel at the start: 10.0 kg, now 80.0 kg"] },
    },
    car: {
      tyres: [0, 1, 2, 3].map((i) => ({ c: 96 + i, psi: 23.1, wear: 30 + i, brake_c: 600 })),
      tyre: 17, tyre_age: lap - 1, tyre_laps: 30, battery: 64, mode: 1, used: 20, gained: 18,
      fuel_laps: 1.4, engine_c: 119, limiter: false,
      damage: { front_left_wing: 0, front_right_wing: 0, rear_wing: 0, floor: 12, diffuser: 0, sidepod: 0, gearbox: 3, engine: 4, brakes: 0 },
      faults: [], wear_parts: { ice: 5, mguh: 4, mguk: 1, es: 2, ce: 2, tc: 2 },
    },
    fast: fast(lap, dist),
    log: [
      { t: lap * 90 - 20, kind: "overtake", a: ME, b: ME + 1, value: null },
      { t: lap * 90 - 80, kind: "penalty", a: ME, b: null, value: 3 },
    ],
  };
}

function fast(lap, dist, over = {}) {
  return {
    t: lap * 90 + dist / 55, lap, lap_ms: Math.round((dist / LENGTH) * 90000), dist, pos: ME + 1,
    sector: dist < 1700 ? 0 : dist < 3400 ? 1 : 2, s1: dist >= 1700 ? 30123 : null,
    s2: dist >= 3400 ? 30456 : null, counts: true, why_not: null, pit: 0,
    gap: Math.round(40 * Math.sin(dist / 700)) / 100, expect_ms: 90500,
    cars: NAMES.map((_, i) => {
      const [x, z] = i === ME - 1 ? at(0) : at(dist + (ME - i) * 190);
      return [x, z, (ME - i) * 1.4, 0];
    }),
    ...over,
  };
}

/** A time trial: the driver alone, and nothing about a race. */
function trial() {
  const all = race(6);
  return {
    state: all.state,
    drive: { ...all.drive, uid: "made-up-2", kind: "trial", laps_total: null, me: 0, cars: [{ name: null, number: 1 }] },
    laps: all.laps.map((l) => ({ ...l, pos: null, wear: null })),
    race: { ...all.race, cars: [null], ahead: null, behind: null, loss: null, sets: [], window: null, game_rejoin: null, forecast: [], cuts: null, penalty_s: null },
    car: { ...all.car, fuel_laps: null },
    fast: { ...all.fast, pos: null, cars: [[...at(2000), 0, 0]] },
    log: [{ t: 500, kind: "lap", a: 0, b: null, value: 90000 }],
  };
}

const practice = () => {
  const all = race(5);
  return {
    ...all,
    drive: { ...all.drive, uid: "made-up-3", kind: "practice", laps_total: null },
    race: { ...all.race, ahead: null, behind: null, loss: null, sets: [], window: null },
  };
};

// --- its server --------------------------------------------------------------------------

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon" };
const ORDER = ["state", "drive", "laps", "race", "car", "coach", "fast", "log"];

async function serveLive(dist) {
  const clients = new Set();
  let last = {};
  let up = true;
  let id = 0;
  const frame = (event, data) => `event: ${event}\nid: ${++id}\ndata: ${JSON.stringify(data)}\n\n`;
  const server = createServer((request, response) => {
    const path = request.url.split("?")[0];
    if (path === "/api/live") {
      if (!up) return response.destroy();
      response.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-cache" });
      response.flushHeaders();
      clients.add(response);
      request.on("close", () => clients.delete(response));
      for (const kind of ORDER) if (last[kind] !== undefined) response.write(frame(kind, last[kind]));
      return;
    }
    if (path.startsWith("/api/")) {
      // Enough for the header of the other pages.
      response.writeHead(200, { "Content-Type": "application/json" });
      return response.end(path === "/api/status" ? '{"recording":false,"state":"stopped","processing":null}' : '{"total":0,"items":[]}');
    }
    let file = join(dist, path === "/" ? "index.html" : path);
    if (!existsSync(file)) file = join(dist, "index.html");
    response.writeHead(200, { "Content-Type": TYPES[extname(file)] ?? "application/octet-stream" });
    response.end(readFileSync(file));
  });
  await new Promise((ok) => server.listen(0, "127.0.0.1", ok));

  const send = (kind, data) => {
    last[kind] = data;
    for (const client of clients) client.write(frame(kind, data));
  };
  const live = {
    url: `http://127.0.0.1:${server.address().port}`,
    beating: true,
    send,
    /** All of one moment, in the order of the stream. */
    show(all) {
      for (const kind of ORDER) if (all[kind] !== undefined) send(kind, all[kind]);
    },
    /** A new start: what a tab that connects now is given. */
    set(all) {
      last = {};
      live.show(all);
    },
    down() {
      up = false;
      for (const client of clients) client.destroy();
      clients.clear();
    },
    up() {
      up = true;
    },
    clients: () => clients.size,
  };
  // As the service does while nothing changes.
  const heart = setInterval(() => live.beating && last.state && send("state", last.state), 1000);
  const close = () => {
    clearInterval(heart);
    server.closeAllConnections();
    server.close();
  };
  atEnd(close);
  live.close = close;
  return live;
}

// --- in the page -------------------------------------------------------------------------

const text = (selector) => [...document.querySelectorAll(selector)].map((e) => e.textContent.trim()).join(" | ");
const body = () => document.querySelector("main").textContent;

const fits = () => {
  const root = document.documentElement;
  const clipped = [...document.querySelectorAll(".live-drive .pan")]
    .filter((e) => e.scrollHeight > e.clientHeight + 2 || e.scrollWidth > e.clientWidth + 2)
    .map((e) => `${e.className} "${e.textContent.slice(0, 30)}" ${e.scrollWidth}x${e.scrollHeight} in ${e.clientWidth}x${e.clientHeight}`);
  return { wide: root.scrollWidth - root.clientWidth, high: root.scrollHeight - innerHeight, clipped };
};

/** Where every box and value of "While driving" is. */
const places = () => {
  const found = {};
  const note = (selector, edges) =>
    document.querySelectorAll(selector).forEach((e, i) => {
      const r = e.getBoundingClientRect();
      found[`${selector} ${i}`] = edges.map((edge) => r[edge]);
    });
  note(".live-drive .pan", ["left", "top", "width", "height"]);
  note(".live-drive .dt > .wt", ["left", "top", "width", "height"]);
  // Numbers and lines of text: their place, not their width.
  note(".live-drive .x:not(.wear)", ["left", "top"]);
  note(".live-drive .wear", ["top"]);
  note(".live-drive .temp", ["top"]);
  note(".live-drive .tr", ["left", "top"]);
  note(".live-drive .gapbox .ex", ["left", "top"]);
  note(".live-drive .differs", ["left", "top"]);
  note(".live-drive .who", ["right", "top"]);
  note(".live-drive .dw", ["left", "top", "width", "height"]);
  return found;
};

const sizes = () => {
  const small = [];
  const need = (selector, least) => {
    for (const e of document.querySelectorAll(selector)) {
      const size = parseFloat(getComputedStyle(e).fontSize);
      if (e.textContent.trim() && size < least) small.push(`${selector} "${e.textContent.trim().slice(0, 30)}" ${size.toFixed(1)} px, at least ${least}`);
    }
  };
  need(".live-drive .x", 70);
  need(".live-drive .tr", 40);
  need(".live-drive .ex", 40);
  need(".live-drive .dw:not(.on) .l", 30);
  need(".live-drive .dw.on span:not(.ic)", 40);
  need(".live-drive .l", 30);
  need(".live-drive .differs", 30);
  return small;
};

/** The same checks as on the other pages, without what only they have. */
async function looks(tab, what) {
  const found = await tab.run(audit, { bests: [], chosen: null });
  // A very long name ends in "…" in a list, with the whole of it as its title.
  const wrong = ["header", "contrast", "sideways", "cut", "words"]
    .flatMap((key) => found[key].map((f) => `${key}: ${f}`))
    .filter((f) => !/^cut: .*(<(div r|td) name>)/.test(f));
  must(!wrong.length, `${what}: ${wrong.slice(0, 6).join("; ")}`);
}

const quiet = (tab, what) => {
  // The one failed load that is meant: the server was taken away.
  const errors = tab.take().errors.map((e) => e.text).filter((t) => !t.includes("/api/live"));
  must(!errors.length, `${what}: ${errors.slice(0, 4).join("; ")}`);
};

// --- the checks --------------------------------------------------------------------------

export async function liveChecks(context) {
  const { report, edge, app } = context;
  const server = await serveLive(join(app, "frontend", "dist"));
  const tab = await edge.tab({ width: 1920, height: 1080 });
  const check = (requirement, what, fn) => report.check(requirement, `live: ${what}`, fn);

  const shows = (selector, part) =>
    tab.until((s, p) => [...document.querySelectorAll(s)].some((e) => e.textContent.includes(p)), [selector, part], `"${part}" in ${selector}`);
  const open = async (view, all, plan = null) => {
    server.beating = true;
    server.up();
    server.set(all);
    await tab.open(`${server.url}/#/live?view=${view}`);
    await tab.run((p) => (p ? localStorage.setItem("live-plan", p) : localStorage.removeItem("live-plan")), plan && JSON.stringify(plan));
    await tab.reload();
    await tab.until(() => !!document.querySelector(".live, .live-over p"), [], "the live page");
    await sleep(150);
  };
  const PLAN = { uid: UID, stops: 0, lap: 14, set: "16|0|14", by: "engineer" };

  await check("R1.3,R1.7", "what it says without a drive, and that it connects again", async () => {
    server.set({ state: { ...STATE, state: "no_recorder" } });
    await tab.open(`${server.url}/#/live`);
    await shows(".live-over", "The recorder is closed");
    const cases = [
      [{ state: "waiting" }, "Waiting for a drive"],
      [{ state: "no_recorder", problem: "port", port: 20888 }, "Another program has port 20888"],
      [{ state: "waiting", problem: "live_service" }, "The live service isn't running"],
      [{ state: "waiting", problem: "unsupported" }, "This game isn't supported yet"],
    ];
    for (const [state, words] of cases) {
      server.send("state", { ...STATE, ...state });
      await shows(".live-over", words);
    }
    server.down();
    await shows(".live-over", "The library isn't running");
    server.set({ state: { ...STATE, state: "waiting" } });
    server.up();
    await shows(".live-over", "Waiting for a drive");
    quiet(tab, "without a drive");
  });

  await check("R1.4-R1.6", "old values never look live", async () => {
    await open("drive", race());
    const stale = () => tab.run(() => !!document.querySelector(".live.stale"));
    must(!(await stale()), "stale while live");
    server.beating = false;
    await shows(".dw", "No data for");
    must(await stale(), "not greyed while nothing arrives");
    server.beating = true;
    await tab.until(() => !document.querySelector(".live.stale"), [], "live again");
    const cases = [
      [{ state: "silent", silent_s: 12 }, "No data for 12 s"],
      [{ state: "live", problem: "error" }, "values may be old"],
      [{ state: "ended" }, "The drive has ended"],
      [{ state: "ended", problem: "recorder" }, "The recorder window was closed"],
    ];
    for (const [state, words] of cases) {
      server.send("state", { ...STATE, ...state });
      await shows(".dw", words);
      must(await stale(), `${words}: not greyed`);
    }
    server.send("state", STATE);
    server.down();
    await shows(".live-over", "The library isn't running");
    server.up();
    await tab.until(() => !!document.querySelector(".live:not(.stale)"), [], "the drive after the library is back");
    quiet(tab, "old values");
  });

  for (const [width, height] of [[1920, 1080], [1920, 940], [1366, 768]]) {
    await check("R2,R3", `both views at ${width}x${height}, light and dark`, async () => {
      await tab.size(width, height);
      for (const view of ["drive", "all"]) {
        for (const scheme of ["light", "dark"]) {
          await tab.emulate(scheme);
          await open(view, race(), PLAN);
          await tab.settle(6);
          const here = `${view}, ${scheme}`;
          await looks(tab, here);
          const fit = await tab.run(fits);
          if (view === "drive") {
            must(fit.wide <= 0 && fit.high <= 0, `${here}: scrolls by ${fit.wide} x ${fit.high} px`);
            must(!fit.clipped.length, `${here}: cut off: ${fit.clipped.join("; ")}`);
            for (const [name, want] of [["pos", `P${ME + 1}`], ["lap", `8 / ${LAPS}`], ["ahead", "1.4"], ["behind", "1.4"], ["stop", "In 6 laps"]]) {
              const got = await tab.run(text, `[data-v="${name}"]`);
              must(got === want, `${here}: ${name} shows "${got}", expected "${want}"`);
            }
            for (const word of ["Battery", "64 %", "+1.4", "Gap to your best lap, 3", "Medium, 7 laps", "31 %", "Expected 1:30.5"]) {
              must((await tab.run(body)).includes(word), `${here}: "${word}" is missing`);
            }
          } else {
            must(fit.wide <= 0, `${here}: ${fit.wide} px wider than the window`);
            for (const word of ["Battle", "All cars", "Next stop", "Circuit", "What happened", "Tyre wear and brakes", "Energy and fuel", "Engine and damage", "Weather", "Your laps", "22.5 s", "from real F1, may be a few seconds off", "If you stop on lap 14"]) {
              must((await tab.run(body)).includes(word), `${here}: "${word}" is missing`);
            }
            if (width === 1920) {
              // R3.11: only the driver's laps are below the first screen.
              const low = await tab.run(() => Math.max(...[...document.querySelectorAll(".strip, .warnrow, .cols .pan")].map((e) => e.getBoundingClientRect().bottom)));
              if (height === 940) must(low <= 940, `${here}: ends at ${low.toFixed(0)} px, below the first screen`);
              const name = await tab.run(() => {
                const svg = document.querySelector(".map svg");
                const label = [...svg.querySelectorAll("text")].find((t) => t.textContent === "Featherstonehaugh");
                if (!label) return null;
                const [s, t] = [svg.getBoundingClientRect(), label.getBoundingClientRect()];
                return { left: t.left - s.left, right: s.right - t.right };
              });
              must(name && name.left >= 0 && name.right >= 0, `${here}: the name at the edge of the map is cut: ${JSON.stringify(name)}`);
            }
          }
        }
      }
      quiet(tab, "both views");
    });
  }

  await tab.emulate("light");
  await tab.size(1920, 1080);

  for (const height of [1080, 940]) {
    await check("R2.2,R2.3", `"While driving" through a race at 1920x${height}: sizes, and nothing moves`, async () => {
      await tab.size(1920, height);
      await open("drive", race(1, 300), PLAN);
      await sleep(300);
      const first = await tab.run(places);
      const moved = new Set();
      const small = new Set();
      const look = async (what, all) => {
        server.show(all);
        await tab.settle(4);
        const now = await tab.run(places);
        for (const [name, was] of Object.entries(first)) {
          const is = now[name];
          if (!is) moved.add(`${what}: ${name} is gone`);
          else if (was.some((v, i) => Math.abs(v - is[i]) > 1)) moved.add(`${what}: ${name} from ${was.map(Math.round)} to ${is.map(Math.round)}`);
        }
        (await tab.run(sizes)).forEach((s) => small.add(s));
        const fit = await tab.run(fits);
        if (fit.high > 0 || fit.clipped.length) moved.add(`${what}: scrolls or cuts: ${fit.high} ${fit.clipped.join("; ")}`);
      };
      for (let lap = 1; lap <= LAPS; lap += 1) await look(`lap ${lap}`, race(lap, (lap * 733) % LENGTH || 100));
      const odd = (what, change) => {
        const all = race(12, 3600);
        change(all);
        return look(what, all);
      };
      await odd("first, nobody ahead", (a) => { a.race.ahead = null; a.fast.pos = 1; a.race.cars[ME].pos = 1; });
      await odd("last, nobody behind", (a) => { a.race.behind = null; a.fast.pos = 20; });
      await odd("long names, big gaps", (a) => { a.race.ahead.car = 3; a.race.behind.car = 3; a.fast.cars[3][2] = 88.8; a.fast.gap = -12.3; });
      await odd("new gaps", (a) => { a.race.ahead.change = null; a.race.behind.change = -1.2; });
      await odd("no best lap", (a) => { a.race.reference = null; a.fast.gap = null; a.fast.expect_ms = null; });
      await odd("a broken wing", (a) => { a.car.damage.front_left_wing = 40; });
      await odd("safety car", (a) => { a.race.safety_car = 1; });
      await odd("yellow", (a) => { a.race.yellow_m = 0; });
      await odd("in the pits", (a) => { a.fast.pit = 2; a.fast.why_not = "pit"; a.fast.counts = false; });
      await odd("after the stop", (a) => { a.race.cars[ME].stops = 1; });
      await odd("short of fuel, hot", (a) => { a.car.fuel_laps = -0.6; a.car.engine_c = 140; a.car.battery = 3; a.car.tyres.forEach((t) => { t.c = 125; t.wear = 100; }); a.race.cuts = 2; });
      await odd("nothing known", (a) => {
        a.car = Object.fromEntries(Object.keys(a.car).map((k) => [k, k === "tyres" ? a.car.tyres.map(() => ({ c: null, psi: null, wear: null, brake_c: null })) : null]));
        a.fast = { ...a.fast, lap: null, pos: null, gap: null, expect_ms: null };
      });
      await odd("silent", (a) => { a.state = { ...STATE, state: "silent", silent_s: 125 }; });
      await odd("error", (a) => { a.state = { ...STATE, problem: "error" }; });
      await odd("half a drive", (a) => { a.state = { ...STATE, problem: "incomplete" }; });
      must(!moved.size, [...moved].slice(0, 6).join("; "));
      must(!small.size, [...small].slice(0, 6).join("; "));
      quiet(tab, "through a race");
    });
  }

  await tab.size(1920, 1080);

  await check("R4", "the plan with mouse and keyboard, and after a reload", async () => {
    await open("all", race());
    const lap = () => tab.run(() => document.querySelector('[role="slider"]')?.getAttribute("aria-valuenow") ?? null);
    must((await lap()) === null, "a plan before one was chosen");
    await tab.click(() => [...document.querySelectorAll(".cells button")].find((b) => b.textContent.startsWith("Lap 12")));
    must((await lap()) === "12", `after a click on the box of lap 12 the plan is lap ${await lap()}`);
    await tab.run(() => document.querySelector('[role="slider"]').focus());
    for (const [key, want] of [["ArrowRight", "13"], ["ArrowRight", "14"], ["ArrowLeft", "13"]]) {
      await tab.key(key);
      await tab.settle(2);
      must((await lap()) === want, `after ${key} the plan is lap ${await lap()}, not ${want}`);
    }
    await tab.click(() => [...document.querySelectorAll(".chip")].find((b) => b.textContent.includes("Hard")));
    const chosen = () => tab.run(text, '.chip[aria-pressed="true"]');
    must((await chosen()).includes("Hard"), `the tyre is "${await chosen()}"`);
    await tab.reload();
    await tab.until(() => !!document.querySelector('[role="slider"]'), [], "the plan after a reload");
    must((await lap()) === "13" && (await chosen()).includes("Hard"), "the plan is another one after a reload");
    await tab.run(() => { location.hash = "#/live?view=drive"; });
    await shows(".stopbox", "Next stop, lap 13");
    await shows(".stopbox", "Hard");
    quiet(tab, "the plan");
  });

  await check("R6", "a time trial and a practice", async () => {
    for (const [all, words] of [[trial(), "No rivals in a time trial."], [practice(), "No gaps outside a race."]]) {
      for (const view of ["all", "drive"]) {
        await open(view, all);
        await tab.settle(4);
        if (view === "all") await shows("main", words);
        else await shows("main", "Last lap");
        await looks(tab, `${all.drive.kind}, ${view}`);
        must(!(await tab.run(body)).includes("Next stop"), `${all.drive.kind}, ${view}: a plan outside a race`);
      }
    }
    quiet(tab, "outside a race");
  });

  await check("R1.7", "every field of every message taken away", async () => {
    let tried = 0;
    for (const view of ["all", "drive"]) {
      await open(view, race(), PLAN);
      const whole = race();
      for (const kind of ORDER) {
        const paths = [];
        const walk = (value, path, depth) => {
          if (!value || typeof value !== "object" || depth > 2) return;
          // Of a list, the first entry and the driver's stand for all.
          const keys = Array.isArray(value) ? [...new Set([0, Math.min(ME, value.length - 1)])] : Object.keys(value);
          for (const key of keys) {
            if (key < 0) continue;
            paths.push([...path, key]);
            walk(value[key], [...path, key], depth + 1);
          }
        };
        walk(whole[kind], [], 0);
        for (const path of [[], ...paths]) {
          const copy = JSON.parse(JSON.stringify({ all: whole[kind] }));
          let holder = copy;
          const keys = ["all", ...path];
          for (const key of keys.slice(0, -1)) holder = holder[key];
          const key = keys.at(-1);
          // Gone, then null.
          for (const gone of [undefined, null]) {
            if (gone === undefined && !path.length) continue;
            if (gone === undefined) delete holder[key];
            else holder[key] = null;
            server.send(kind, copy.all);
            await tab.settle(2);
            const bad = await tab.run(() => {
              const main = document.querySelector("main");
              if (!main?.textContent.trim()) return "an empty page";
              return /NaN|undefined|\bnull\b|Infinity|\[object/.exec(main.innerHTML)?.[0] ?? null;
            });
            must(!bad, `${view}: without ${kind}.${path.join(".")} the page holds "${bad}"`);
            const errors = tab.take().errors;
            must(!errors.length, `${view}: without ${kind}.${path.join(".")}: ${errors[0]?.text}`);
            tried += 1;
          }
          server.send(kind, whole[kind]);
        }
      }
    }
    return `${tried} times`;
  });

  await check("Q2", "pictures per second while 20 messages a second arrive", async () => {
    const notes = [];
    for (const view of ["all", "drive"]) {
      await open(view, race(), PLAN);
      let dist = 2000;
      let n = 0;
      const timer = setInterval(() => {
        dist += 3;
        n += 1;
        server.send("fast", fast(8, dist % LENGTH));
        if (n % 4 === 0) server.send("car", race(8, dist).car);
        if (n % 10 === 0) server.send("race", race(8, dist).race);
      }, 50);
      await sleep(500);
      const seen = await tab.run(() => new Promise((done) => {
        const times = [];
        requestAnimationFrame(function next(now) {
          times.push(now);
          if (now - times[0] < 5000) return requestAnimationFrame(next);
          const gaps = times.slice(1).map((t, i) => t - times[i]);
          done({ rate: (gaps.length * 1000) / (now - times[0]), longest: Math.max(...gaps) });
        });
      }));
      clearInterval(timer);
      must(seen.rate >= 30 && seen.longest <= 100, `${view}: ${seen.rate.toFixed(0)} a second, the longest ${seen.longest.toFixed(0)} ms`);
      notes.push(`${view} ${seen.rate.toFixed(0)}/s, longest ${seen.longest.toFixed(0)} ms`);
    }
    quiet(tab, "speed");
    return notes.join("; ");
  });

  await check("Q2", "nothing is drawn in a hidden tab, and without motion the cars jump", async () => {
    await open("all", race());
    const car = () => tab.run(() => document.querySelector('.map [data-car="0"]').getAttribute("transform"));
    const hide = (hidden) =>
      tab.run((h) => {
        Object.defineProperty(document, "hidden", { configurable: true, get: () => h });
        document.dispatchEvent(new Event("visibilitychange"));
      }, hidden);
    await hide(true);
    const before = await car();
    server.send("fast", fast(8, 2600));
    await sleep(300);
    const hidden = await car();
    await hide(false);
    if (hidden !== before) fail("a car moved in a hidden tab");
    await tab.until((b) => document.querySelector('.map [data-car="0"]').getAttribute("transform") !== b, [before], "the car after the tab is shown");
    await tab.emulate("light", true);
    await open("all", race());
    const places = new Set([await car()]);
    server.send("fast", fast(8, 2400));
    for (let i = 0; i < 12; i++) {
      places.add(await car());
      await sleep(10);
    }
    await tab.emulate("light");
    must(places.size <= 2, `with reduced motion the car was drawn in ${places.size} places for one step`);
    quiet(tab, "hidden tab");
  });

  await acChecks({ report, tab, server });

  await check("013 R3.1", "F1 23 takes the page back after a drive of the other game", async () => {
    await open("all", race());
    await shows("main", "Battle");
    server.send("drive", { uid: "made-up-ac", game: "assetto_corsa", kind: "race" });
    await shows("main", "The other cars aren't shown yet.");
    must(!(await tab.run(body)).includes("Battle"), "parts of F1 23 stayed");
    server.show({ ...race(), drive: { ...race().drive, game: "f1_23" } });
    await shows("main", "Battle");
    must(!(await tab.run(body)).includes("aren't shown yet"), "parts of the other game stayed");
    quiet(tab, "both games");
  });

  await tab.close();
  server.close();
}
