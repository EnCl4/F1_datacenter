// `live`, the part for Assetto Corsa (specs/013-assetto-corsa-live): made-up messages in the
// shapes of src/rdc/live/ac/messages.py, sent by the server of use_live.mjs.
import { audit } from "./audit.mjs";
import { must, sleep } from "./util.mjs";

const ORDER = ["state", "drive", "race", "car", "laps", "fast"];
const STATE = { state: "live", silent_s: null, reading: false, problem: null, port: null };
const LENGTH = 4000;
const SHAPE = Array.from({ length: LENGTH / 4 }, (_, i) => {
  const angle = (i / (LENGTH / 4)) * 2 * Math.PI;
  return [Math.round(700 * Math.cos(angle)), Math.round(420 * Math.sin(angle))];
});
const LONG = "A very long made-up name of a circuit with a layout for endurance and more";

/** Every message of one moment of a race; `lap` is the one being driven. */
function race(lap = 4, dist = 1620) {
  const done = Array.from({ length: lap - 1 }, (_, i) => ({
    lap: i + 1, ms: 92000 + ((i * 370) % 900), sectors: [30100, 31000, 30900], counts: i > 0,
    why_not: i > 0 ? null : "first_lap", tyre: "Made-up medium (M)", age: i + 1, pos: 3, stop_s: null,
  }));
  return {
    state: { ...STATE },
    drive: {
      uid: "made-up-ac", game: "assetto_corsa", kind: "race", track: "Made-up circuit", car: "Made-up car GT",
      length_m: LENGTH, laps_total: 12, shape: SHAPE, shape_from: "game", shape_closed: true,
      corners: [
        { name: "First turn", from_m: 300, to_m: 520 }, { name: "Long left", from_m: 1200, to_m: 1500 },
        { name: "Main straight", from_m: 3900, to_m: 80 },
      ],
      addon: "missing",
    },
    race: {
      place: 3, place_at: "line", start_place: 7, finished: false,
      reference: { ms: 92000, from: "lap 2 of this drive", sectors: [30100, 31000, 30900], differs: ["tyre age: 1 lap, now 3 laps"] },
    },
    car: {
      tyres: [0, 1, 2, 3].map((i) => ({ in_c: 78 + 6 * i, mid_c: 84 + 5 * i, out_c: 91 + 3 * i, core_c: 84, psi: 26.1, wear: 1.5 })),
      tyre: "Made-up medium (M)", tyre_age: lap - 1, fuel_l: 22.4, fuel_laps: 7.47, fuel_spare: 2.06,
      fuel_off: false, bias: 58.5, damage: [0, 0, 0, 0, 0], air_c: 24, track_c: 31.5, grip: 98,
    },
    laps: done,
    fast: fast(lap, dist),
  };
}

function fast(lap, dist, over = {}) {
  const [x, z] = SHAPE[Math.floor((((dist % LENGTH) + LENGTH) % LENGTH) / 4) % SHAPE.length];
  return {
    t: lap * 92 + dist / 43, lap, lap_ms: Math.round((dist / LENGTH) * 92000), dist, x, z,
    delta_ms: Math.round(400 * Math.sin(dist / 700)) - 100, expect_ms: 91820, counts: true, why_not: null,
    pit: 0, sector: dist < 1300 ? 0 : dist < 2700 ? 1 : 2,
    sectors: [dist >= 1300 ? 30050 : null, dist >= 2700 ? 31120 : null, null], brake: 25, pos: 3, paused: false,
    ...over,
  };
}

/** A practice: no place, no forecast at the finish. */
function practice() {
  const all = race(3);
  all.drive = { ...all.drive, uid: "made-up-ac-2", kind: "practice", laps_total: null };
  all.race = { place: null, place_at: null, start_place: null, finished: false, reference: null };
  all.car = { ...all.car, fuel_spare: null };
  all.fast = { ...all.fast, pos: null, delta_ms: null, expect_ms: null };
  return all;
}

// --- in the page -------------------------------------------------------------------------

const text = (selector) => [...document.querySelectorAll(selector)].map((e) => e.textContent.trim()).join(" | ");
const page = () => document.querySelector("main").textContent;

const fits = () => {
  const root = document.documentElement;
  const clipped = [...document.querySelectorAll(".live .pan, .live .warnrow")]
    .filter((e) => e.scrollHeight > e.clientHeight + 2 || e.scrollWidth > e.clientWidth + 2)
    .map((e) => `${e.className} "${e.textContent.slice(0, 30)}" ${e.scrollWidth}x${e.scrollHeight} in ${e.clientWidth}x${e.clientHeight}`);
  return { wide: root.scrollWidth - root.clientWidth, high: root.scrollHeight - innerHeight, clipped };
};

const places = () => {
  const found = {};
  const note = (selector, edges) =>
    document.querySelectorAll(selector).forEach((e, i) => {
      const r = e.getBoundingClientRect();
      found[`${selector} ${i}`] = edges.map((edge) => r[edge]);
    });
  note(".ac-drive .pan", ["left", "top", "width", "height"]);
  note(".ac-drive .x", ["left", "top"]);
  note(".ac-drive .gap > .l", ["left", "top"]);
  note(".ac-drive .fuel > .l", ["left", "top"]);
  note(".ac-drive .posbox .l", ["left", "top"]);
  note(".ac-drive .gap > .say", ["left", "top"]);
  note(".ac-drive .foot", ["left", "top", "width", "height"]);
  note(".ac-drive .dw", ["left", "top", "width", "height"]);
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
  need(".ac-drive .x", 70);
  need(".ac-drive .say", 40);
  need(".ac-drive .dw.on span:not(.ic)", 40);
  need(".ac-drive .dw:not(.on) .l", 30);
  need(".ac-drive .l", 30);
  return small;
};

// --- the checks --------------------------------------------------------------------------

export async function acChecks({ report, tab, server }) {
  const check = (requirement, what, fn) => report.check(requirement, `live, Assetto Corsa: ${what}`, fn);
  const shows = (selector, part) =>
    tab.until((s, p) => [...document.querySelectorAll(s)].some((e) => e.textContent.includes(p)), [selector, part], `"${part}" in ${selector}`);
  const open = async (view, all) => {
    server.beating = true;
    server.up();
    server.set({});
    for (const kind of ORDER) if (all[kind] !== undefined) server.send(kind, all[kind]);
    await tab.open(`${server.url}/#/live?view=${view}`);
    await tab.reload();
    await tab.until(() => !!document.querySelector(".live.live-ac, .live.live-d .ac-drive, .live-over p"), [], "the live page");
    await sleep(150);
  };
  const send = async (all) => {
    for (const kind of ORDER) if (all[kind] !== undefined) server.send(kind, all[kind]);
    await tab.settle(4);
  };
  // A very long name in the header may end in "…", with the whole of it as its title.
  const looks = async (what, longNames = false) => {
    const found = await tab.run(audit, { bests: [], chosen: null });
    const wrong = ["header", "contrast", "sideways", "cut", "words"]
      .flatMap((k) => found[k].map((f) => `${k}: ${f}`))
      .filter((f) => !(longNames && /^cut: .*(<p >|<p> "Assetto Corsa)/.test(f)));
    must(!wrong.length, `${what}: ${wrong.slice(0, 6).join("; ")}`);
  };
  const whole = async (what) => {
    const fit = await tab.run(fits);
    must(fit.wide <= 0, `${what}: ${fit.wide} px wider than the window`);
    must(!fit.clipped.length, `${what}: cut off: ${fit.clipped.join("; ")}`);
    return fit;
  };
  const quiet = (what) => {
    const errors = tab.take().errors.map((e) => e.text).filter((t) => !t.includes("/api/live"));
    must(!errors.length, `${what}: ${errors.slice(0, 4).join("; ")}`);
  };

  for (const [width, height] of [[1920, 1080], [1920, 940], [1366, 768]]) {
    await check("R3.1,R3.2", `both views at ${width}x${height}, light and dark`, async () => {
      await tab.size(width, height);
      for (const view of ["drive", "all"]) {
        for (const scheme of ["light", "dark"]) {
          await tab.emulate(scheme);
          await open(view, race());
          await tab.settle(6);
          const here = `${view}, ${scheme}`;
          await looks(here);
          const fit = await tab.run(fits);
          must(fit.wide <= 0, `${here}: ${fit.wide} px wider than the window`);
          if (width === 1920) {
            await whole(here);
            must(fit.high <= 0, `${here}: scrolls by ${fit.high} px`);
          }
          must((await tab.run(text, ".liveof")).includes("Assetto Corsa, Made-up circuit, race"), `${here}: the header`);
          const words = view === "drive"
            ? ["P3", "at the line", "Lap 4 / 12", "No warnings", "Difference to your best lap", "Expected 1:31.8", "Differs: tyre age", "Fuel, laps", "7.5", "Forecast: 2.1 laps to spare"]
            : ["This lap counts", "At the line, up 4 from the start", "Forecast: 2.1 laps to spare", "This lap, sector by sector",
              "Reference: lap 2 of this drive, 1:32.000", "Circuit", "First turn", "Tyres, Made-up medium (M), 3 laps",
              "Conditions and car", "Grip", "58.5 %", "No damage", "Your laps", "first lap",
              "The other cars aren't shown yet.", "No plan for stops in this version."];
          const body = await tab.run(page);
          for (const word of words) must(body.includes(word), `${here}: "${word}" is missing`);
        }
      }
      quiet("both views");
    });
  }

  await tab.emulate("light");

  for (const height of [1080, 940]) {
    await check("R3.12", `"While driving" at 1920x${height}: sizes, and nothing moves`, async () => {
      await tab.size(1920, height);
      await open("drive", race(2, 300));
      await sleep(200);
      const first = await tab.run(places);
      const moved = new Set();
      const small = new Set();
      const look = async (what, all) => {
        await send(all);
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
      for (let lap = 2; lap <= 12; lap += 1) await look(`lap ${lap}`, race(lap, (lap * 733) % LENGTH));
      const odd = (what, change) => {
        const all = race(6, 3600);
        change(all);
        return look(what, all);
      };
      await odd("a big difference", (a) => { a.fast.delta_ms = -12345; a.race.reference.from = "lap 13 on 25 September"; });
      await odd("much that differs", (a) => { a.race.reference.differs = ["tyre compound: Made-up soft, now Made-up hard", "tyre wear at the start: 0 %, now 40 %", "fuel at the start: 20.0 L, now 60.0 L"]; });
      await odd("no best lap", (a) => { a.race.reference = null; a.fast.delta_ms = null; a.fast.expect_ms = null; });
      await odd("in the pits", (a) => { a.fast.pit = 2; a.fast.delta_ms = null; });
      await odd("off the track", (a) => { a.fast.counts = false; a.fast.why_not = "off_track"; });
      await odd("short of fuel", (a) => { a.car.fuel_laps = 0.4; a.car.fuel_spare = -3.6; });
      await odd("damage", (a) => { a.car.damage = [40, 0, 0, 0, 0]; });
      await odd("fuel off", (a) => { a.car.fuel_off = true; a.car.fuel_laps = null; a.car.fuel_spare = null; });
      await odd("nothing known", (a) => {
        a.car = Object.fromEntries(Object.keys(a.car).map((k) => [k, null]));
        a.fast = Object.fromEntries(Object.keys(a.fast).map((k) => [k, null]));
        a.race = { place: null, place_at: null, start_place: null, finished: false, reference: null };
        a.laps = [];
      });
      await odd("finished", (a) => {
        a.race = { ...a.race, finished: true, reference: null };
        a.fast = { ...a.fast, lap: null, lap_ms: null, delta_ms: null, expect_ms: null, sectors: null };
      });
      await odd("paused", (a) => { a.fast.paused = true; });
      await odd("silent", (a) => { a.state = { ...STATE, state: "silent", silent_s: 125 }; });
      await odd("error", (a) => { a.state = { ...STATE, problem: "error" }; });
      must(!moved.size, [...moved].slice(0, 6).join("; "));
      must(!small.size, [...small].slice(0, 6).join("; "));
      quiet("through a race");
    });
  }

  await tab.size(1920, 1080);

  await check("R3.7", "the three warnings", async () => {
    for (const view of ["drive", "all"]) {
      await open(view, race());
      await shows(".live", "No warnings");
      const all = race();
      all.car.damage = [12, 0, 0, 0, 0];
      await send(all);
      await shows(".live", "New damage");
      const short = race();
      short.drive.uid = "made-up-ac-3";
      short.car.fuel_spare = -0.6;
      await send(short);
      await shows(".live", "0.6 laps short");
      await looks(`fuel short, ${view}`);
      const cut = race();
      cut.drive.uid = "made-up-ac-4";
      cut.fast.counts = false;
      cut.fast.why_not = "off_track";
      await send(cut);
      await shows(".live", "This lap doesn't count");
      await looks(`lap off the track, ${view}`);
      await whole(`a warning, ${view}`);
    }
    quiet("warnings");
  });

  await check("R3.3,R3.4,R3.10", "pause, finish, practice, fuel off, 2 and 5 sectors, no map, open circuit, long names", async () => {
    const cases = {
      pause: [(a) => { a.fast.paused = true; }, { drive: ["Paused"], all: ["Paused"] }],
      finish: [(a) => {
        a.race = { ...a.race, finished: true, reference: null };
        a.fast = { ...a.fast, lap: null, lap_ms: null, delta_ms: null, expect_ms: null, sectors: null, counts: null };
      }, { drive: ["Finished", "at the finish", "The race is over"], all: ["Finished", "In place 3", "The race is over"] }],
      "fuel off": [(a) => { a.car.fuel_off = true; a.car.fuel_laps = null; a.car.fuel_spare = null; }, { drive: ["Fuel use is switched off"], all: ["Fuel use is switched off"] }],
      "before a full lap": [(a) => { a.car.fuel_laps = null; a.car.fuel_spare = null; a.race.reference = null; a.fast.delta_ms = null; a.laps = []; },
        { drive: ["After a full lap", "The difference comes after the first counting lap."], all: ["After a full lap", "No reference lap yet", "No lap is finished yet."] }],
      "2 sectors": [(a) => { a.fast.sectors = [30050, null]; a.laps.forEach((l) => { l.sectors = [45000, 47000]; }); }, { all: ["S2"] }],
      "5 sectors": [(a) => { a.fast.sectors = [18050, 18100, null, null, null]; a.laps.forEach((l) => { l.sectors = [18000, 18200, 18300, 18400, 19100]; }); }, { all: ["S5"] }],
      "no map": [(a) => { a.drive.shape = null; a.drive.corners = null; }, { all: ["The map comes after your first full lap."] }],
      "open circuit": [(a) => { a.drive.shape = SHAPE.slice(0, 700); a.drive.shape_closed = false; }, { all: ["Circuit", "you"] }],
      "long names": [(a) => {
        a.drive.track = LONG;
        a.drive.car = `${LONG} car`;
        a.drive.corners = [{ name: LONG, from_m: 100, to_m: 300 }];
        a.car.tyre = "Made-up extra super ultra soft qualifying (XSSQ)";
        a.laps.forEach((l) => { l.why_not = "incomplete"; l.counts = false; l.stop_s = 123.4; });
      }, { drive: ["P3"], all: ["stop 123.4 s"] }],
      "a long shape": [(a) => { a.drive.shape = Array.from({ length: 8000 }, (_, i) => SHAPE[Math.floor(i / 8)]); }, { all: ["Circuit"] }],
    };
    for (const [name, [change, views]] of Object.entries(cases)) {
      for (const [view, words] of Object.entries(views)) {
        const all = race();
        change(all);
        await open(view, all);
        await tab.settle(4);
        for (const word of words) await shows("main", word);
        await looks(`${name}, ${view}`, name === "long names");
        // No box of the page may cut anything.
        const fit = await whole(`${name}, ${view}`);
        must(fit.high <= 0, `${name}, ${view}: scrolls by ${fit.high} px`);
      }
    }
    for (const view of ["drive", "all"]) {
      await open(view, practice());
      await shows("main", view === "drive" ? "races only" : "Places in races only");
      const body = await tab.run(page);
      for (const word of ["Forecast", "at the finish", "P3"]) must(!body.includes(word), `practice, ${view}: holds "${word}"`);
      await looks(`practice, ${view}`);
    }
    quiet("odd drives");
  });

  await check("R3.3", "every field of every message taken away", async () => {
    let tried = 0;
    for (const view of ["all", "drive"]) {
      await open(view, race());
      const full = race();
      for (const kind of ORDER) {
        const paths = [];
        const walk = (value, path, depth) => {
          if (!value || typeof value !== "object" || depth > 2) return;
          const keys = Array.isArray(value) ? [...new Set([0, value.length - 1])] : Object.keys(value);
          for (const key of keys) {
            if (key < 0) continue;
            paths.push([...path, key]);
            walk(value[key], [...path, key], depth + 1);
          }
        };
        walk(full[kind], [], 0);
        for (const path of [[], ...paths]) {
          const copy = JSON.parse(JSON.stringify({ all: full[kind] }));
          let holder = copy;
          const keys = ["all", ...path];
          for (const key of keys.slice(0, -1)) holder = holder[key];
          const key = keys.at(-1);
          for (const gone of [undefined, null]) {
            if (gone === undefined && !path.length) continue;
            // Without its game a drive is one of the other game.
            if (kind === "drive" && (!path.length || path[0] === "game")) continue;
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
          server.send(kind, full[kind]);
        }
      }
    }
    return `${tried} times`;
  });

  await check("R3.2", "pictures per second while 20 messages a second arrive", async () => {
    const notes = [];
    for (const view of ["all", "drive"]) {
      await open(view, race());
      let dist = 1620;
      let n = 0;
      const timer = setInterval(() => {
        dist += 3;
        n += 1;
        server.send("fast", fast(4, dist % LENGTH));
        if (n % 4 === 0) server.send("car", race(4, dist).car);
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
    quiet("speed");
    return notes.join("; ");
  });
}
