// `views`: every page with every drive that has a full lap, light and dark, 900 and 1500 px.
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { audit, placeholder } from "./audit.mjs";
import { unexpected } from "./kit.mjs";
import { gameOf, lapTime, localMonth, sessionType } from "./util.mjs";

const PAGES = ["Home", "After the drive", "Lap", "Car", "Race", "Month"];
const CHECKS = [
  ["header", "R1.1", "name, logo and the same 6 links"],
  ["contrast", "R1.3", "contrast of every text at least 4.5:1"],
  ["sideways", "R1.5", "no sideways scrolling"],
  ["cut", "R1.5", "no text cut off"],
  ["empty", "R1.6", "no empty chart or map"],
  ["words", "R1.6", "no NaN, undefined, null, Infinity, [object"],
  ["console", "R1.5,R1.6", "no console error"],
  ["requests", "Q5", "nothing asked from anywhere but this server"],
  ["best", "R11.3", "session type and car type next to every best lap"],
];
const NEEDS_CONTENT = ["contrast", "sideways", "cut", "empty", "words", "console", "requests", "best"];

/** Buttons found by their text, and a wait for what they open. */
const press = (selector, text) => async (tab) => {
  await tab.click((s, t) => window.$$(s).find((e) => e.textContent.trim().startsWith(t)), selector, text);
  await tab.ready();
};
const pressAll = (...steps) => async (tab) => {
  for (const step of steps) await step(tab);
};

function listViews({ drives, bare, notes }) {
  const views = [];
  const add = (page, name, hash, open) => views.push({ page, name, hash, open });
  add("Home", "home", "#/");
  // Home shows one game at a time (feature 012).
  const games = [...new Set(drives.all.map(gameOf))];
  if (games.length > 1) for (const game of games) add("Home", `home, ${game}`, `#/?game=${game}`);
  // The circuits are opened in the game of the race, which has the most of them.
  const wall = `#/?game=${gameOf(drives.race ?? drives.all[0])}`;
  const months = [...new Set([...drives.full, ...notes].map((d) => localMonth(d.started_at)))].sort();
  for (const month of months) add("Month", `month ${month}`, `#/month/${month}`);
  if (notes.length) {
    const month = localMonth(notes[0].started_at);
    // The page keeps what was opened while it isn't left, so a second press would close it.
    const opened = async (tab) => {
      await tab.run(() => {
        const button = window.$$(".daynote")[0];
        if (button.getAttribute("aria-expanded") !== "true") button.click();
      });
      await tab.ready();
    };
    add("Month", `month ${month}, a note opened`, `#/month/${month}`, opened);
    add("Month", `remove window ${month}`, `#/month/${month}`, pressAll(opened, async (tab) => {
      await tab.run(() => document.querySelector("[data-remove]").click());
      await tab.until(() => !!document.querySelector("dialog[open]"));
    }));
  }
  add("Month", "month without driving", "#/month/2000-01");

  for (const d of drives.full) {
    const u = d.session_uid;
    add("After the drive", `drive ${u}`, `#/drive/${u}`);
    add("After the drive", `drive ${u}, all laps`, `#/drive/${u}?show=laps`);
    add("Lap", `lap ${u}`, `#/lap/${u}`);
    add("Car", `car ${u}`, `#/car/${u}`);
    add("Race", `race ${u}`, `#/race/${u}`);
  }
  for (const d of [drives.empty, drives.emptyRace].filter(Boolean)) {
    const u = d.session_uid;
    add("After the drive", `drive without a full lap ${u}`, `#/drive/${u}`);
    add("Lap", `lap, no full lap ${u}`, `#/lap/${u}`);
    add("Car", `car, no full lap ${u}`, `#/car/${u}`);
    add("Race", `race, no full lap ${u}`, `#/race/${u}`);
  }

  // The states behind a click or a parameter, on drives that differ most.
  for (const card of [0, 1]) {
    add("Home", `home, circuit ${card + 1} open`, wall, async (tab) => {
      await tab.run((i) => {
        const open = window.$$(".wall > button[aria-expanded=true]")[0];
        if (open) open.click();
        const cards = window.$$(".wall > button");
        cards[Math.min(i, cards.length - 1)].click();
      }, card);
      await tab.ready();
    });
  }
  // A race of Assetto Corsa has no other cars to chart.
  const sample = [drives.race, drives.partRace].filter((d) => d && gameOf(d) === "f1_23");
  for (const d of sample) {
    const u = d.session_uid;
    add("Race", `race ${u}, gap`, `#/race/${u}?show=gap`);
    add("Race", `race ${u}, lap times`, `#/race/${u}?show=pace`);
    add("Race", `race ${u}, all cars and sets`, `#/race/${u}`,
      pressAll(press("main button", "All cars"), press("main button", "Every set")));
  }
  for (const d of [drives.race, drives.twoSetups, drives.threeLaps].filter(Boolean)) {
    const u = d.session_uid;
    for (const view of ["zones", "replay"]) add("Lap", `lap ${u}, ${view}`, `#/lap/${u}?view=${view}`);
    add("Lap", `lap ${u}, alone`, `#/lap/${u}?against=none`);
    for (const view of ["fuel", "setup"]) add("Car", `car ${u}, ${view}`, `#/car/${u}?view=${view}`);
  }
  if (drives.race) {
    const u = drives.race.session_uid;
    add("Lap", `lap ${u}, a part selected`, `#/lap/${u}?from=1000&to=1600`);
    add("Lap", `lap ${u}, the replay of a part`, `#/lap/${u}?view=replay&from=1000&to=1600`);
    add("Lap", `lap ${u}, more charts`, `#/lap/${u}`, press("main button", "More charts"));
    add("Lap", `lap ${u}, unrolled`, `#/lap/${u}`, press("main button", "Unroll the lap"));
    add("Lap", `lap ${u}, compare with`, `#/lap/${u}`, press("main button", "Compare with…"));
    for (const show of ["surface", "brake", "pressure", "wear"]) add("Car", `car ${u}, ${show}`, `#/car/${u}?show=${show}`);
    add("Car", `car ${u}, all values`, `#/car/${u}?view=all`);
    const fuel = gameOf(drives.race) === "f1_23" ? "Battery and fuel" : "Fuel";
    for (const table of ["Damage", fuel, "Tyre temperatures", "Brakes, pressure and wear"]) {
      add("Car", `car ${u}, ${table}`, `#/car/${u}?view=all`, press(".car-metrics button", table));
    }
  }
  // What only a drive of Assetto Corsa shows.
  const assetto = drives.full.find((d) => gameOf(d) === "assetto_corsa");
  if (assetto) {
    const u = assetto.session_uid;
    for (const show of ["surface_in", "surface", "surface_out", "brake", "pressure", "wear"]) {
      add("Car", `car ${u}, ${show}`, `#/car/${u}?show=${show}`);
    }
    add("Car", `car ${u}, fuel`, `#/car/${u}?view=fuel`);
    add("Car", `car ${u}, all values`, `#/car/${u}?view=all`);
    for (const table of ["Damage", "Fuel", "Tyre temperatures", "Brakes, pressure and wear"]) {
      add("Car", `car ${u}, ${table}`, `#/car/${u}?view=all`, press(".car-metrics button", table));
    }
    add("Lap", `lap ${u}, alone`, `#/lap/${u}?against=none`);
    add("Lap", `lap ${u}, more charts`, `#/lap/${u}`, press("main button", "More charts"));
  }
  if (bare) add("Lap", "a lap without a trace", bare);
  if (drives.twoSetups) {
    const u = drives.twoSetups.session_uid;
    add("Car", `car ${u}, two setups compared`, `#/car/${u}?view=setup`, async (tab) => {
      await tab.run(() => window.$$(".car-compare button")[1]?.click());
      await tab.ready();
    });
  }
  if (drives.race) {
    const u = drives.race.session_uid;
    add("After the drive", `list of drives ${u}`, `#/drive/${u}`, async (tab) => {
      await press("button.sesb", "")(tab);
      await tab.run(() => document.querySelector(".filters input[type=checkbox]").click());
      await tab.ready();
    });
    add("After the drive", `delete window ${u}`, `#/drive/${u}`, async (tab) => {
      await tab.run(() => window.__byText("main button", "Delete this drive").click());
      await tab.until(() => !!document.querySelector("dialog[open]"));
    });
  }
  return views;
}

export async function views(context) {
  const { report, drives, api, edge, url, out, only } = context;
  const origin = new URL(url).origin;
  const circuits = (await api("circuits")).items;
  const bests = [
    ...drives.all.filter((d) => d.best_lap_ms).map((d) => [d.session_uid, d.best_lap_ms, d.session_type_name, d.car_type_name]),
    ...circuits.flatMap((c) => c.best.map((b) => [b.session_uid, b.lap_time_ms, b.session_type_name, b.car_type_name])),
  ].map(([uid, ms, type, car]) => ({ uid, text: lapTime(ms), type: sessionType(type).toLowerCase(), car: car.toLowerCase() }));

  let bare = null; // a lap without a trace in a drive that has full laps
  for (const d of drives.full) {
    const lap = (await api.once(`sessions/${d.session_uid}/laps`)).items.find((l) => l.has_trace === false);
    if (!lap) continue;
    bare = `#/lap/${d.session_uid}/${lap.lap_number}`;
    break;
  }
  const notes = (await api("deleted-drives").catch(() => ({ items: [] }))).items;
  let list = listViews({ ...context, bare, notes });
  if (only) list = list.filter((v) => `${v.page} ${v.name} ${v.hash}`.toLowerCase().includes(only.toLowerCase()));
  if (!list.length) return report.line("not run", "views", `no view matches "${only}"`);

  // check -> page -> {views, problem -> [where]}
  const results = new Map(CHECKS.map(([key]) => [key, new Map(PAGES.map((p) => [p, { views: 0, empty: 0, problems: new Map() }]))]));
  const note = (key, view, where, problem) => {
    const problems = results.get(key).get(view.page).problems;
    if (!problems.has(problem)) problems.set(problem, []);
    problems.get(problem).push(where);
  };

  const run = async (scheme) => {
    const tab = await edge.tab({ scheme, width: 900 });
    if (context.readOnly) await context.readOnly(tab);
    await tab.open(url);
    for (const view of list) {
      let empty = false;
      try {
        // A page without the drive's address is left first, so its state starts anew.
        tab.take();
        await tab.hash("#/month/1999-01");
        tab.take();
        await tab.size(900);
        await tab.hash(view.hash);
        empty = await tab.run(placeholder);
        if (view.open && !empty) await view.open(tab);
        const chosen = /^#\/(?:drive|lap|car|race)\/(\d+)/.exec(view.hash)?.[1] ?? null;
        for (const width of [900, 1500]) {
          if (width !== 900) {
            await tab.size(width);
            await tab.settle(3);
            await tab.ready();
          }
          const found = await tab.run(audit, { bests, chosen });
          const where = `${view.hash} ${scheme} ${width}px`;
          for (const [key, problems] of Object.entries(found)) for (const p of problems) note(key, view, where, p);
        }
        if (/^(delete|remove) window/.test(view.name)) await tab.key("Escape");
      } catch (error) {
        note("console", view, `${view.hash} ${scheme}`, `the view could not be checked: ${error.message.slice(0, 200)}`);
        await tab.open(url);
      }
      const { errors, requests } = tab.take();
      for (const text of await unexpected(errors, api)) note("console", view, `${view.hash} ${scheme}`, text);
      for (const asked of requests) {
        if (/^(data|blob|about):/.test(asked)) continue;
        if (new URL(asked).host !== new URL(origin).host) note("requests", view, `${view.hash} ${scheme}`, asked.slice(0, 150));
      }
      for (const [key] of CHECKS) {
        const entry = results.get(key).get(view.page);
        entry.views++;
        if (empty) entry.empty++;
      }
    }
    await tab.close();
  };
  await Promise.all(["light", "dark"].map(run));

  const full = {};
  for (const [key, requirement, what] of CHECKS) {
    for (const page of PAGES) {
      const { views: count, empty, problems } = results.get(key).get(page);
      if (!count) continue;
      const title = `${page}: ${what}`;
      if (problems.size) {
        const lines = [...problems].map(([problem, where]) => `${problem}  [${where.length}x, first: ${where[0]}]`);
        full[title] = [...problems].map(([problem, where]) => ({ problem, where }));
        report.line("FAILED", requirement, title, lines, `${problems.size} kind(s)`);
      } else if (empty === count && NEEDS_CONTENT.includes(key)) {
        report.line("not run", requirement, title, [], "the page is not there yet");
      } else {
        report.line("ok", requirement, title, [], `${count} views${empty ? `, ${empty} of them not there yet` : ""}`);
      }
    }
  }
  writeFileSync(join(out, "views.json"), JSON.stringify(full, null, 1), "utf8");
}
