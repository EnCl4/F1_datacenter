// `use`: dark or light, choosing a drive, panels without data, and the keyboard.
import { kit, pickedFor } from "./kit.mjs";
import {
  clock, dayLong, dayShort, fail, lapTime, localDay, localMonth, monthName, must, notRun, plural, same, sessionType,
} from "./util.mjs";

// --- R1.2 ---------------------------------------------------------------------------------

export async function theme(context) {
  const k = await kit(context, { scheme: "light" });
  const { tab } = k;
  await k.check("R1.2", "follows Windows until a choice, then keeps the choice", async () => {
    // Another name of the same server, so that the choice doesn't reach the other tabs.
    await tab.open(context.url.replace("127.0.0.1", "localhost"));
    await tab.run(() => localStorage.removeItem("rdc-theme"));
    await tab.reload();
    const mode = () => tab.run(() => {
      const colour = [document.body, document.documentElement]
        .map((e) => getComputedStyle(e).backgroundColor.match(/[\d.]+/g).map(Number))
        .find((c) => c.length < 4 || c[3] > 0);
      return (colour[0] + colour[1] + colour[2]) / 3 > 128 ? "light" : "dark";
    });
    const expect = async (want, when) => {
      await tab.settle(3);
      same(await mode(), want, `the mode ${when}`);
      same(await k.text("header .right button"), want === "light" ? "Dark mode" : "Light mode", `the button ${when}`);
    };
    await expect("light", "with Windows in light");
    await tab.emulate("dark");
    await expect("dark", "after Windows changed to dark");
    await tab.reload();
    await expect("dark", "after a reload with Windows in dark");
    await tab.emulate("light");
    await expect("light", "after Windows changed back");
    await k.press("header .right button");
    await expect("dark", "after choosing dark");
    await tab.reload();
    await expect("dark", "after a reload, chosen dark, Windows light");
    await tab.emulate("dark");
    await tab.emulate("light");
    await expect("dark", "after Windows changed twice, chosen dark");
    await k.press("header .right button");
    await tab.emulate("dark");
    await tab.reload();
    await expect("light", "after a reload, chosen light, Windows dark");
  });
  await tab.run(() => localStorage.removeItem("rdc-theme")).catch(() => {});
  await tab.close();
}

// --- R2 -----------------------------------------------------------------------------------

/** One row of the list of drives, as it has to read. */
const rowFor = (d) => [
  `${dayShort(d.started_at)}, ${clock(d.started_at)}`,
  d.track_name,
  `${sessionType(d.session_type_name)} · ${d.car_type_name}`,
  plural(d.num_full_laps, "lap"),
  d.best_lap_ms ? lapTime(d.best_lap_ms) : d.num_full_laps ? "no counting lap" : "no full lap",
];

const newestFirst = (drives) => [...drives].sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at));

/** The rows the list has to show, worked out from the answer about drives. */
const wanted = (drives, { category = "", track = null, from = "", to = "", all = false } = {}) =>
  newestFirst(drives).filter((d) => {
    const day = localDay(d.started_at);
    return (all || d.num_full_laps > 0) && (track === null || d.track_id === track) &&
      (!category || d.session_category === category) && (!from || day >= from) && (!to || day <= to);
  });

const readRows = (k) => k.tab.run(() => window.$$(".plist .pw .prow").map((row) =>
  [...row.children].slice(1, 7).map((c) => c.textContent.replace(/\s+/g, " ").trim())));

async function openList(k) {
  await k.go(`#/drive/${k.drives.race.session_uid}`);
  // The list stays open from one page to the next.
  if (!(await k.count(".plist"))) await k.press(".pick .sesb");
  await k.tab.until(() => !!document.querySelector(".plist .prow"), [], "the list of drives");
}

async function choosing(k) {
  const { drives, tab } = k;
  const all = drives.all;

  await k.check("R2.1,R2.5", "a chosen drive stays, and reads the same on the 4 pages of a drive", async () => {
    const d = wanted(all, { category: "race" }).find((r) => r.session_uid !== drives.full[0].session_uid);
    await k.go("#/");
    await k.press("header nav a", "After the drive");
    await k.press(".pick .sesb");
    await k.press(".plist .prow", `${dayShort(d.started_at)}, ${clock(d.started_at)} ${d.track_name}`);
    same(await k.picked(), pickedFor(d), "After the drive, chosen from the list");
    for (const page of ["Lap", "Car", "Race", "Home", "Lap", "Month", "After the drive"]) {
      await k.press("header nav a", page);
      if (page !== "Home" && page !== "Month") same(await k.picked(), pickedFor(d), `the drive on ${page}`);
    }
  });

  await k.check("R2.2,R2.3,R2.4", "the list and its filters show the drives of the server, newest first", async () => {
    await openList(k);
    const compare = async (filter, what) => {
      await tab.settle(2);
      const want = wanted(all, filter);
      const got = await readRows(k);
      same(got.length, want.length, `${what}: number of rows`);
      want.forEach((d, i) => same(got[i].slice(0, 5), rowFor(d), `${what}: row ${i + 1}`));
      same(await k.texts(".plist h3"), [...new Set(want.map((d) => monthName(localMonth(d.started_at))))], `${what}: months`);
    };
    const clear = () => k.press(".filters button", "Clear filters");
    const select = (track) => tab.set(() => document.querySelector(".filters select"), String(track ?? ""));
    const date = (which, day) => tab.set((i) => window.$$(".filters input[type=date]")[i], day, which);
    await compare({}, "without filters");
    for (const [text, category] of [["Race", "race"], ["Qualifying", "qualifying"], ["Practice", "practice"], ["Time trial", "time_trial"]]) {
      await k.press(".filters button", text);
      await compare({ category }, `type ${text}`);
    }
    await clear();
    const counts = new Map();
    for (const d of drives.full) counts.set(d.track_id, (counts.get(d.track_id) ?? 0) + 1);
    const track = [...counts].sort((a, b) => b[1] - a[1])[0][0];
    await select(track);
    await compare({ track }, "one circuit");
    await k.press(".filters button", "Race");
    await compare({ track, category: "race" }, "circuit and type");
    await clear();
    const days = wanted(all).map((d) => localDay(d.started_at));
    const [to, from] = [days[Math.floor(days.length / 4)], days[Math.floor((3 * days.length) / 4)]];
    await date(0, from);
    await compare({ from }, `from ${from}`);
    await date(1, to);
    await compare({ from, to }, `from ${from} to ${to}`);
    await clear();
    await tab.run(() => document.querySelector(".filters input[type=checkbox]").click());
    await compare({ all: true }, "with the drives without a full lap");
    must(wanted(all, { all: true }).length > wanted(all).length, "the library has no drive without a full lap to hide");
    await date(0, "2001-01-01");
    await date(1, "2001-01-02");
    same(await readRows(k), [], "rows for days without a drive");
    must((await k.text(".plist"))?.includes("No drives match"), "no sentence for a filter that matches nothing");
    await clear();
    await compare({}, "after Clear filters");
    return `${all.length} drives`;
  });

  await k.check("R2.7", "'Your best here' on the fastest drive of each circuit, type and car type", async () => {
    await openList(k);
    await tab.run(() => document.querySelector(".filters input[type=checkbox]").click());
    await tab.settle(2);
    const key = (d) => `${d.track_id}|${d.session_type_name}|${d.formula}`;
    const best = new Map();
    for (const d of all.filter((d) => d.best_lap_ms)) best.set(key(d), Math.min(best.get(key(d)) ?? Infinity, d.best_lap_ms));
    const want = newestFirst(all).map((d) => (d.best_lap_ms && d.best_lap_ms === best.get(key(d)) ? "Your best here" : ""));
    same((await readRows(k)).map((r) => r[5] ?? ""), want, "the marks, row by row");
    return `${want.filter(Boolean).length} marks`;
  });

  await k.check("R2.6", "Earlier and Later go to the next drive with a full lap, one click each", async () => {
    const full = newestFirst(drives.full);
    await k.go(`#/drive/${full[0].session_uid}`);
    const disabled = (text) => tab.run((t) => window.$$(".pick button").find((b) => b.textContent.includes(t)).disabled, text);
    must(await disabled("Later drive"), "Later drive is not disabled on the newest drive");
    for (let i = 1; i < full.length; i++) {
      await k.press(".pick button", "← Earlier drive");
      same(await k.picked(), pickedFor(full[i]), `after ${i} times Earlier`);
    }
    must(await disabled("Earlier drive"), "Earlier drive is not disabled on the oldest drive with a full lap");
    for (let i = full.length - 2; i >= full.length - 4 && i >= 0; i--) {
      await k.press(".pick button", "Later drive");
      same(await k.picked(), pickedFor(full[i]), "after Later");
    }
    return `${full.length} drives`;
  });
}

// --- R1.6 ---------------------------------------------------------------------------------

/** What the page says below the choice of a drive, and whether it drew any chart. */
const panel = (k) => k.tab.run(() => {
  const main = document.querySelector("main");
  const parts = [...main.children].filter((e) => !e.matches(".pick, .lap-choice"));
  return {
    texts: parts.flatMap((part) => [part, ...part.querySelectorAll("*")])
      .filter((e) => !e.closest("button") && [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()))
      .map((e) => e.innerText.replace(/\s+/g, " ").trim()),
    charts: main.querySelectorAll("svg[data-chart], svg[data-map]").length,
    tables: main.querySelectorAll("table").length,
  };
});

async function withoutData(k) {
  const { drives, api } = k;

  await k.check("R1.6", "a time trial on Race: one sentence, no chart, a way to a race", async () => {
    await k.go(`#/race/${drives.trial.session_uid}`);
    const got = await panel(k);
    same(got, { texts: ["This drive isn't a race."], charts: 0, tables: 0 }, "the page");
    const race = newestFirst(drives.full.filter((d) => d.session_category === "race"))[0];
    await k.press("main button", "Open your newest race");
    same((await k.picked()), pickedFor(race), "the drive after the button");
  });

  const bare = drives.noSetup ?? drives.empty;
  await k.check("R1.6", "a drive without a setup on Car: one sentence, no drawing", async () => {
    if (!bare) notRun("the library has no drive without a setup");
    const setups = await api("setups");
    must(!setups.items.some((r) => r.session_uid === bare.session_uid), "the drive chosen for this has a setup");
    await k.go(`#/car/${bare.session_uid}?view=setup`);
    const got = await panel(k);
    same(got.texts, ["No setup was recorded for this drive."], "the texts");
    same([got.charts, got.tables, await k.count("main [data-tyre]")], [0, 0, 0], "charts, tables and tyres");
  });

  // Laps that the server says have no trace: one among full laps, one in a drive without any.
  const bare_laps = [];
  for (const group of [drives.full, drives.all.filter((d) => !d.num_full_laps)]) {
    for (const d of group) {
      const { items } = await api.once(`sessions/${d.session_uid}/laps`);
      const l = items.find((l) => l.has_trace === false);
      if (!l) continue;
      bare_laps.push({ drive: d, ...l });
      break;
    }
  }
  await k.check("R1.6", "a lap without a trace on Lap: one sentence, no chart, can't be chosen, no error", async () => {
    if (!bare_laps.length) notRun("every lap of the library has a trace");
    for (const lap of bare_laps) {
      const where = `lap ${lap.lap_number} of ${lap.drive.session_uid}`;
      const refusal = await api(`sessions/${lap.drive.session_uid}/laps/${lap.lap_number}/trace`).then(() => null, (e) => e);
      same(refusal?.code, "trace_unavailable", `${where}: the server asked for its trace`);
      await k.go(`#/lap/${lap.drive.session_uid}/${lap.lap_number}`);
      const got = await panel(k);
      same([got.charts, got.tables], [0, 0], `${where}: charts and tables`);
      const sentence = lap.lap_time_ms === null ? "This lap was not finished and has no charts." : "This lap has no charts.";
      same(got.texts.filter((t) => t !== `Lap ${lap.lap_number}`), [sentence], `${where}: the sentence`);
      const off = await k.tab.run((n) => [...document.querySelector(".lap-choice select").options].find((o) => o.value === n).disabled, String(lap.lap_number));
      must(off, `${where}: it can be chosen in the list of laps`);
    }
    return `${bare_laps.length} laps`;
  });
}

// --- R1.8 ---------------------------------------------------------------------------------

/**
 * Tab through the page. Gives back what can be seen and clicked but was never reached, what
 * has no visible focus, and what reacts to the mouse without being able to take the focus.
 */
async function walk(k) {
  const { tab } = k;
  await tab.run(() => {
    window.scrollTo(0, 0);
    window.$$("[data-kb]").forEach((e) => e.removeAttribute("data-kb"));
  });
  const faint = [];
  let started = false;
  for (let i = 0; i < 600; i++) {
    await tab.key("Tab");
    const at = await tab.run((first) => {
      const e = document.activeElement;
      if (!e || e === document.body) return null;
      if (first && e.dataset.kb === "first") return "round";
      if (e.dataset.kb) return null;
      e.dataset.kb = first ? "1" : "first";
      const s = getComputedStyle(e);
      const visible = (s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== "none";
      return visible ? { faint: null } : { faint: `<${e.tagName.toLowerCase()} ${e.getAttribute("class") ?? ""}> "${e.textContent.trim().slice(0, 40)}"` };
    }, started);
    if (at === "round") break;
    if (!at) continue;
    started = true;
    if (at.faint) faint.push(at.faint);
  }
  const rest = await tab.run(() => {
    const name = (e) => `<${e.tagName.toLowerCase()} ${e.getAttribute("class") ?? ""}> "${(e.getAttribute("aria-label") ?? e.textContent).trim().slice(0, 40)}"`;
    const scope = document.querySelector("dialog[open]") ?? document;
    const can = "a[href], button, input, select, textarea, summary, [role=slider], [role=button], [role=switch], [tabindex]:not([tabindex='-1'])";
    const all = [...scope.querySelectorAll(can)].filter((e) => e.checkVisibility({ visibilityProperty: true }) && !e.disabled);
    const missed = all.filter((e) => !e.dataset.kb).map(name);
    // What React listens to for a click has to be one of them, or inside one. The points of
    // Home's chart have buttons below that do the same.
    const mouseOnly = [...scope.querySelectorAll("main *, header *")].filter((e) => {
      const props = e[Object.keys(e).find((key) => key.startsWith("__reactProps"))];
      return props?.onClick && !e.closest(can) && !e.matches("g.point");
    }).map(name);
    return { missed: missed.slice(0, 8), mouseOnly: mouseOnly.slice(0, 8), count: all.length };
  });
  return { ...rest, faint: [...new Set(faint)].slice(0, 8) };
}

export async function reach(k) {
  const all = await walk(k);
  if (all.missed.length) fail(`not reached with Tab: ${all.missed.join("; ")}`);
  if (all.mouseOnly.length) fail(`only the mouse can click: ${all.mouseOnly.join("; ")}`);
  if (all.faint.length) fail(`no visible focus on: ${all.faint.join("; ")}`);
  return all.count;
}

async function keyboard(k) {
  const { tab, drives, api } = k;
  const race = drives.race.session_uid;
  const enter = () => k.keys("Enter");
  const after = async (pattern, what) => {
    await enter();
    await k.addressBecomes(pattern).catch(() => fail(`${what}: the address stayed ${pattern}`));
  };

  await k.check("R1.8", "keyboard: header and Home", async () => {
    await k.go("#/");
    const count = await reach(k);
    await k.focus("header nav a", "Month");
    await after(/^#\/month\//, "Enter on the link Month");
    await k.go("#/");
    await k.focus(".wall > button");
    await enter();
    await tab.until(() => !!document.querySelector("section.open"), [], "a circuit opened with Enter");
    const count2 = await reach(k);
    await k.focus("section.open .row button");
    await after(/^#\/drive\/\d+/, "Enter on a drive of a circuit");
    await k.go("#/");
    if (await k.count(".last button.go")) {
      await k.focus(".last button.go");
      await after(/view=zones/, "Enter on 'See zone'");
    }
    return `${count} and ${count2} things to reach`;
  });

  await k.check("R1.8", "keyboard: After the drive and the list of drives", async () => {
    await k.go(`#/drive/${race}?show=laps`);
    const count = await reach(k);
    await k.focus(".crow[type=button]");
    await after(/^#\/lap\/.*view=zones/, "Enter on a zone of the ranking");
    await k.go(`#/drive/${race}`);
    await k.focus("svg[role=slider]");
    await k.keys("ArrowRight", 2);
    await after(/^#\/lap\/\d+\/\d+/, "Enter on a lap of the chart of lap times");
    await k.go(`#/drive/${race}`);
    if (await k.count(".plist")) await k.press(".pick .sesb");
    await k.focus(".pick .sesb");
    await enter();
    await tab.until(() => !!document.querySelector(".plist .prow"), [], "the list opened with Enter");
    const rows = await reach(k);
    await k.keys("Escape");
    same(await k.count(".plist"), 0, "the list after Escape");
    must(await tab.run(() => document.activeElement?.classList.contains("sesb")), "the focus did not go back to the choice of a drive");
    await k.focus("main button", "Delete this drive");
    await enter();
    await tab.until(() => !!document.querySelector("dialog[open]"), [], "the delete window opened with Enter");
    must(await tab.run(() => document.activeElement?.id === "delete-name"), "the focus is not in the field of the window");
    await reach(k);
    await k.keys("Escape");
    same(await k.count("dialog[open]"), 0, "the window after Escape");
    must(await tab.run(() => document.activeElement?.textContent === "Delete this drive"), "the focus did not go back to the button");
    return `${count} things on the page, ${rows} with the list open`;
  });

  await k.check("R1.8", "keyboard: Lap, the charts, the map and the replay", async () => {
    await k.go(`#/lap/${race}`);
    await reach(k);
    const metre = () => tab.run(() => Number(document.querySelector('svg[data-chart="Speed"]').dataset.metre));
    await k.focus('svg[data-chart="Speed"]');
    const start = await metre();
    await k.keys("ArrowRight");
    same((await metre()) - start, 10, "metres moved by an arrow key");
    await k.keys("ArrowRight", 1, { shift: true });
    same((await metre()) - start, 110, "metres moved with Shift");
    const from = await metre();
    await k.keys("Enter");
    await k.keys("ArrowRight", 3, { shift: true });
    await enter();
    await k.addressBecomes(/from=\d+/);
    same(/from=(\d+)&to=(\d+)/.exec(await k.address())?.slice(1).map(Number), [from, from + 300], "the part selected with Enter");
    await k.focus('svg[data-chart="Speed"]');
    await k.keys("Escape");
    must(!(await k.address()).includes("from="), "Escape did not go back to the whole lap");
    await k.focus("svg[data-map] [data-zone]");
    await after(/view=zones&zone=\d+/, "Enter on a zone number of the map");
    await reach(k);
    await k.go(`#/lap/${race}?view=replay`);
    await reach(k);
    await tab.run(() => document.activeElement.blur());
    const play = () => k.text("main button.go");
    const at = () => tab.run(() => Number(document.querySelector("input[data-part=slider]").value));
    await k.keys(" ");
    same(await play(), "Pause", "the button after Space");
    await k.keys(" ");
    same(await play(), "Play", "the button after Space again");
    const before = await at();
    await k.keys("ArrowRight");
    const zones = (await api.once(`sessions/${race}/zones`)).zones;
    const next = zones.find((z) => z.start_m > before + 1) ?? zones[0];
    must(Math.abs((await at()) - next.start_m) <= 2, `the right arrow went to ${await at()} m, the next zone starts at ${next.start_m} m`);
  });

  await k.check("R1.8", "keyboard: Car", async () => {
    await k.go(`#/car/${race}`);
    await reach(k);
    await k.focus("[data-chart='Lap time']");
    const before = await k.address();
    await k.keys("ArrowLeft");
    await enter();
    await tab.until((b) => location.hash !== b, [before], "a lap chosen with the arrow keys and Enter");
    await k.focus("main svg g[role=button][aria-pressed=false]");
    const label = await tab.run(() => document.activeElement.getAttribute("aria-label").split(" tyre")[0]);
    await enter();
    same(await tab.run(() => document.querySelector("main g[role=button][aria-pressed=true]")?.getAttribute("aria-label").split(" tyre")[0]), label, "the tyre chosen with Enter");
    await k.go(`#/car/${race}?view=all`);
    await reach(k);
    await k.go(`#/car/${(drives.twoSetups ?? drives.race).session_uid}?view=setup`);
    await reach(k);
  });

  await k.check("R1.8", "keyboard: Race", async () => {
    await k.go(`#/race/${race}`);
    await reach(k);
    const rival = () => tab.run(() => window.$$(".srow[aria-pressed=true]").map((e) => e.textContent.trim()).join());
    const before = await rival();
    await k.focus(".srow[aria-pressed=false]");
    await enter();
    must((await rival()) !== before, "Enter on a car of the standings chose no other rival");
    const words = () => k.text(".rc p[aria-live]");
    const said = await words();
    await k.focus(".rc svg[role=slider]");
    await k.keys("ArrowLeft", 3);
    must((await words()) !== said, "the arrow keys on the race chart changed nothing");
  });

  await k.check("R1.8", "keyboard: Month", async () => {
    const found = several(drives.full);
    await k.go(`#/month/${found?.month ?? localMonth(drives.full[0].started_at)}`);
    await reach(k);
    if (!found) return "no day with several drives at one circuit";
    await k.focus(".daydrive[aria-expanded]");
    await enter();
    await tab.until(() => !!document.querySelector("main td button"), [], "the choice of a drive");
    await tab.settle(2);
    must(await tab.run(() => !!document.activeElement.closest("td")), "the focus did not move to the drives to choose from");
    await k.keys("Escape");
    same(await k.count("main td button[aria-label^='Open the drive']") === 0 || (await k.count(".daydrive[aria-expanded=true]")) === 0, true, "the choice after Escape");
    await k.focus(".daydrive[aria-expanded]");
    await enter();
    await tab.settle(2);
    await after(/^#\/drive\/\d+/, "Enter on Open");
  });
}

/** A day with several drives at one circuit, and a day with exactly one. */
export function several(full) {
  const days = new Map();
  for (const d of full) {
    const key = `${localDay(d.started_at)}|${d.track_id}`;
    days.set(key, [...(days.get(key) ?? []), d]);
  }
  const [, list] = [...days].find(([, list]) => list.length > 1) ?? [];
  return list ? { month: localMonth(list[0].started_at), day: localDay(list[0].started_at), drives: newestFirst(list).reverse() } : null;
}

// --- Q4 -----------------------------------------------------------------------------------

async function animations(context, k) {
  const lap = `#/lap/${context.drives.race.session_uid}`;
  const way = (t) => t.run(() => document.querySelector("svg[data-map] [data-part=road]").getAttribute("d"));
  // Whether the map is still moving after its first picture, unrolling and then selecting.
  const moves = async (t, go) => {
    const changes = [];
    for (const act of [
      () => t.click(() => window.__byText("main button", "Unroll the lap")),
      () => t.hash(`${lap}?from=1000&to=1700`),
    ]) {
      await go(lap);
      await act();
      await t.settle(3);
      const first = await way(t);
      await new Promise((ok) => setTimeout(ok, 900));
      changes.push((await way(t)) !== first);
    }
    return changes;
  };
  await k.check("Q4", "with animations reduced, views change at once", async () => {
    const calm = await kit(context, { reducedMotion: true });
    try {
      const normal = await moves(k.tab, (h) => k.go(h));
      must(normal[0] && normal[1], `without the setting the map does not move either, so this shows nothing: ${normal}`);
      same(await moves(calm.tab, (h) => calm.go(h)), [false, false], "the map moves (unrolling, selecting)");
    } finally {
      await calm.tab.close();
    }
  });
}

export async function chooseChecks(context, k) {
  await choosing(k);
  await withoutData(k);
  await keyboard(k);
  await animations(context, k);
}
