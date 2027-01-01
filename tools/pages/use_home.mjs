// `use`: Home, After the drive and Month, with what has to be on them worked out here from
// the server's answers.
import { several } from "./use_choose.mjs";
import {
  dayShort, gameName, gameOf, lapTime, localDay, localMonth, minutes, monthName, must, notRun, plural, same,
  sessionType, zoneDiff,
} from "./util.mjs";

const seconds = (ms) => (Math.abs(ms) / 1000).toFixed(2);
const newestFirst = (drives) => [...drives].sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at));
const comparable = (d) => `${gameOf(d)}|${d.track_id}|${d.session_type_name}|${d.formula}`;
/** Home shows one game at a time. These checks are made on F1 23, where the library has it. */
const homeGame = (drives) => (drives.all.some((d) => gameOf(d) === "f1_23") ? "f1_23" : gameOf(drives.all[0]));
const homeAddress = (drives) => `#/?game=${homeGame(drives)}`;

/** The newest drive with a counting lap, its zones, and the zone and lap Home has to name. */
async function headline({ drives, api }) {
  const list = newestFirst(drives.full.filter((d) => gameOf(d) === homeGame(drives)));
  const drive = list.find((d) => d.num_counting_laps > 0) ?? list[0];
  const zones = await api.once(`sessions/${drive.session_uid}/zones`);
  let zone = null;
  for (const z of zones.zones) {
    if (z.usual_loss_ms !== null && z.usual_loss_ms >= 30 && (!zone || z.usual_loss_ms > zone.usual_loss_ms)) zone = z;
  }
  // The counting lap, not the reference, whose loss there is closest to the usual one; the later of equals.
  let lap = null;
  let away = Infinity;
  for (const l of zones.laps) {
    const loss = l.zones.find((v) => v.number === zone?.number)?.loss_ms;
    const reference = zones.reference.session_uid === drive.session_uid && zones.reference.lap_number === l.lap_number;
    if (!zone || !l.counts || reference || loss === null || loss === undefined) continue;
    if (Math.abs(loss - zone.usual_loss_ms) <= away) [lap, away] = [l, Math.abs(loss - zone.usual_loss_ms)];
  }
  return { drive, zones, zone, lap };
}

async function home(k) {
  const { tab, drives, api } = k;

  await k.check("R3.1,R3.2", "the newest drive with a counting lap, its zone to work on, and that zone's lap", async () => {
    const { drive, zone, lap } = await headline(k);
    await k.go(homeAddress(drives));
    const counts = drive.num_counting_laps > 0;
    const first = await k.text(".last p.m");
    for (const part of [gameName(drive.game), drive.track_name, sessionType(drive.session_type_name).toLowerCase(), drive.car_type_name]) {
      must(first?.includes(part), `the line above the headline lacks "${part}": ${first}`);
    }
    if (!counts) return "no drive with a counting lap";
    same(await k.text(".last h1"), `Your best is ${lapTime(drive.best_lap_ms)}.${zone ? ` Zone ${zone.number} is where you usually lose most.` : ""}`, "the headline");
    if (!zone || !lap) return "no zone to open for this drive";
    must((await k.text(".last p:not(.m.s):last-of-type"))?.startsWith(`About ${seconds(zone.usual_loss_ms)} s there on a normal lap.`), `the note is not "About ${seconds(zone.usual_loss_ms)} s": ${await k.texts(".last p")}`);
    same(zone.typical_lap, lap.lap_number, "the server's typical lap against the closest loss worked out here");
    same(await k.text(".last button.go"), `See zone ${zone.number}, lap ${lap.lap_number}`, "the button");
    await k.press(".last button.go");
    same(await k.address(), `#/lap/${drive.session_uid}/${lap.lap_number}?view=zones&against=best&zone=${zone.number}`, "the address it opens");
  });

  await k.check("R6.3", "one zone reads the same on Home, After the drive and Lap", async () => {
    const { drive, zone, lap } = await headline(k);
    if (!zone || !lap) notRun("the newest drive has no zone to work on");
    const usual = zoneDiff(zone.usual_loss_ms).replace(" s", "");
    const loss = lap.zones.find((v) => v.number === zone.number).loss_ms;
    const here = zoneDiff(loss).replace(" s", "");
    await k.go(homeAddress(drives));
    must((await k.text(".last")).includes(`About ${usual.replace("+", "")} s there`), `Home does not say ${usual}`);
    await k.go(`#/drive/${drive.session_uid}`);
    const row = (await k.texts("button.crow")).find((t) => t.startsWith(`${zone.number} `));
    must(row?.includes(usual), `After the drive's row of zone ${zone.number} is "${row}", expected ${usual}`);
    const next = await k.text("section.rule p[style]");
    if (next?.startsWith(`Work on zone ${zone.number} `)) must(next.includes(`${usual.replace("+", "")} s`), `"Next time" says: ${next}`);
    await k.go(`#/lap/${drive.session_uid}/${lap.lap_number}?view=zones&zone=${zone.number}`);
    const rail = (await k.texts(".lap-rail button"))[zone.number - 1];
    must(rail?.endsWith(here), `the zone button on Lap is "${rail}", expected ${here}`);
    const heading = await k.text("h2.big");
    if (here !== "equal") must(heading.includes(`${seconds(loss)} s`) && heading.includes(loss > 0 ? "lost" : "gained"), `the heading on Lap is "${heading}", the loss ${loss} ms`);
    await k.go(`#/lap/${drive.session_uid}/${lap.lap_number}`);
    const listed = (await k.texts("button.crow")).find((t) => t.replace("Zone ", "").startsWith(`${zone.number} `));
    must(listed?.includes(here), `the list under the map is "${listed}", expected ${here}`);
    const sign = await tab.run(() => [...document.querySelectorAll("svg[data-map] g > g > text")].map((t) => t.textContent).join(" "));
    if (here !== "equal") must(sign.includes(here), `the unrolled map's texts are "${sign}", expected ${here} among them`);
    return `zone ${zone.number}: usual ${usual}, lap ${lap.lap_number} ${here}`;
  });

  await k.check("R3.3", "every circuit with a full lap, each filling its card, with best lap, drives and last date", async () => {
    const every = (await api("circuits")).items;
    same([...new Set(drives.full.map((d) => d.track_id))].sort(), every.map((c) => c.track_id).sort(), "circuits with a full lap against the server's circuits");
    const circuits = every.filter((c) => gameOf(c) === homeGame(drives));
    await k.go(homeAddress(drives));
    const cards = await tab.run(() => window.$$(".wall > button").map((b) => {
      const svg = b.querySelector("svg");
      const box = svg.querySelector("path").getBBox();
      return {
        texts: [...b.querySelectorAll("h2, div")].map((e) => e.innerText.replace(/\s+/g, " ").trim()),
        wide: box.width,
        high: box.height,
        room: [svg.viewBox.baseVal.width, svg.viewBox.baseVal.height],
      };
    }));
    same(cards.length, circuits.length, "number of circuits");
    circuits.forEach((c, i) => {
      const best = c.best.reduce((a, b) => (!a || b.lap_time_ms < a.lap_time_ms ? b : a), null);
      const here = drives.full.filter((d) => d.track_id === c.track_id);
      same(cards[i].texts, [
        c.track_name,
        best ? lapTime(best.lap_time_ms) : "–",
        best ? `${sessionType(best.session_type_name)} · ${best.car_type_name}` : "No lap counts yet",
        `${plural(here.length, "drive")}, last ${dayShort(newestFirst(here)[0].started_at)}`,
      ], `the card of ${c.track_name}`);
      const fastest = here.filter((d) => d.best_lap_ms).reduce((a, d) => Math.min(a, d.best_lap_ms), Infinity);
      same(best?.lap_time_ms ?? Infinity, fastest, `the best lap of ${c.track_name} against its drives`);
      const extent = (axis) => Math.max(...c.outline.map((p) => p[axis])) - Math.min(...c.outline.map((p) => p[axis]));
      const { wide, high, room } = cards[i];
      const [across, down] = [wide / extent(0), high / extent(1)];
      must(Math.max(across, down) / Math.min(across, down) < 1.015, `${c.track_name} is stretched: ${across.toFixed(4)} and ${down.toFixed(4)} pixels per metre`);
      const share = Math.max(wide / room[0], high / room[1]);
      must(share > 0.85 && share <= 1, `${c.track_name} fills ${(share * 100).toFixed(0)} % of its card`);
    });
    return `${circuits.length} circuits`;
  });

  await k.check("R3.5", "a drive opened from its circuit shows its summary", async () => {
    const circuits = (await api("circuits")).items.filter((c) => gameOf(c) === homeGame(drives));
    for (const [i, c] of circuits.slice(0, 3).entries()) {
      const here = newestFirst(drives.full.filter((d) => d.track_id === c.track_id));
      await k.go(homeAddress(drives));
      await tab.click((n) => window.$$(".wall > button")[n], i);
      await tab.until(() => !!document.querySelector("section.open .row button"), [], "the circuit opened");
      const buttons = await k.texts("section.open .row button");
      same(buttons.length, here.length, `drives listed at ${c.track_name}`);
      const last = here.at(-1);
      await tab.click(() => window.$$("section.open .row button").at(-1));
      await k.addressBecomes(/^#\/drive\//);
      same(await k.address(), `#/drive/${last.session_uid}`, "the drive it opens");
    }
  });
}

async function summary(k) {
  const { tab, drives, api } = k;
  const sample = [...new Set([drives.race, drives.trial, drives.partRace, drives.threeLaps, drives.noCounting, drives.few].filter(Boolean))];

  await k.check("R4.1,R4.2,R4.3", "the four values, the estimate, and every full lap with the others hollow", async () => {
    for (const d of sample) {
      const [zones, { items }] = await Promise.all([api.once(`sessions/${d.session_uid}/zones`), api.once(`sessions/${d.session_uid}/laps`)]);
      await k.go(`#/drive/${d.session_uid}`);
      const where = `${d.track_name} ${d.session_uid}`;
      const stats = await k.texts(".stats > div");
      same(stats.length, 4, `${where}: number of values`);
      must(stats[0].startsWith(`Best lap ${lapTime(d.best_lap_ms)}`), `${where}: ${stats[0]}`);
      must(stats[1].startsWith(`Best zones joined ${lapTime(zones.best_zones_joined_ms)}`), `${where}: ${stats[1]}`);
      if (zones.best_zones_joined_ms !== null) {
        must(/estimate/i.test(stats[1]), `${where}: the joined time is not called an estimate: ${stats[1]}`);
        if (zones.best_zones_gain_ms) must(stats[1].includes(`${seconds(zones.best_zones_gain_ms)} s faster`), `${where}: ${stats[1]}`);
        // Worked out again: the best lap plus the largest gain of a counting lap in each zone.
        const joined = d.best_lap_ms + zones.zones.reduce((sum, z) => sum + Math.min(0, ...zones.laps.filter((l) => l.counts).map((l) => l.zones.find((v) => v.number === z.number)?.loss_ms ?? 0)), 0);
        must(Math.abs(joined - zones.best_zones_joined_ms) <= 2, `${where}: the server joins ${zones.best_zones_joined_ms} ms, its laps give ${joined} ms`);
      }
      same(stats[2], `Drive ${minutes(d.duration_s)}`, `${where}: the length`);
      same(stats[3], `Laps that count ${d.num_counting_laps} of ${d.num_full_laps} full laps`, `${where}: the count`);
      const full = items.filter((l) => l.lap_time_ms !== null);
      const points = await tab.run(() => window.$$("svg[data-chart='Lap times'] g > circle:first-of-type").map((c) => c.getAttribute("fill") === "var(--bg)"));
      same(points, full.map((l) => !l.counts), `${where}: the laps of the chart (true is hollow)`);
      same([full.length, full.filter((l) => l.counts).length], [d.num_full_laps, d.num_counting_laps], `${where}: laps of the list of drives against /laps`);
    }
    return `${sample.length} drives`;
  });

  await k.check("R4.5", "a drive with fewer than 3 full laps says that they are too few", async () => {
    const d = drives.few;
    if (!d) notRun("the library has no drive with 1 or 2 full laps");
    await k.go(`#/drive/${d.session_uid}`);
    const text = await k.text("main");
    must(text.includes("Too few laps"), "the page does not say that the laps are too few");
    same(await k.count("button.crow"), 0, "rows of zones");
    must((await k.texts(".stats > div"))[1].startsWith("Best zones joined – "), "best zones joined shows a value");
    must(!text.includes("Next time"), "there is still a 'Next time'");
    return `${d.num_full_laps} full laps`;
  });

  await k.check("R1.4", "the zone list: lost and gained differ by sign and by the height of the bar", async () => {
    let gained = 0;
    let lost = 0;
    for (const d of [drives.race, drives.trial, ...drives.full.slice(0, 8)]) {
      const zones = await api.once(`sessions/${d.session_uid}/zones`);
      if (!zones.enough_laps || !zones.zones.length) continue;
      const ranked = [...zones.zones].sort((a, b) => (b.usual_loss_ms ?? -Infinity) - (a.usual_loss_ms ?? -Infinity));
      await k.go(`#/drive/${d.session_uid}`);
      const rows = await tab.run(() => window.$$("button.crow").map((row) => ({
        number: Number(row.children[0].textContent),
        text: row.children[2].textContent,
        bar: row.children[1].firstElementChild?.getBoundingClientRect().height ?? 0,
      })));
      same(rows.map((r) => [r.number, r.text]), ranked.map((z) => [z.number, z.usual_loss_ms === null ? "–" : zoneDiff(z.usual_loss_ms).replace(" s", "")]), `${d.track_name}: the ranking`);
      for (const [i, row] of rows.entries()) {
        const loss = ranked[i].usual_loss_ms;
        if (loss === null || Math.abs(loss) < 30) continue;
        must(row.text.startsWith(loss > 0 ? "+" : "−"), `${d.track_name} zone ${row.number}: ${loss} ms reads ${row.text}`);
        same(row.bar, loss > 0 ? 10 : 5, `${d.track_name} zone ${row.number}: height of the bar for ${loss} ms`);
        loss > 0 ? lost++ : gained++;
      }
      if (lost && gained) break;
    }
    must(lost, "no zone with a loss was found to check");
    return `${lost} lost, ${gained} gained`;
  });
}

/**
 * What Month has to show, from the drives with a full lap and the notes of deleted drives
 * (feature 009): the notes count in everything but the new best laps.
 */
export function expectedMonth(full, notes, m) {
  const before = new Map();
  const bests = new Set();
  for (const d of [...newestFirst(full)].reverse()) {
    if (!d.best_lap_ms) continue;
    const old = before.get(comparable(d));
    if (old !== undefined && d.best_lap_ms < old && localMonth(d.started_at) === m) bests.add(d.session_uid);
    before.set(comparable(d), Math.min(old ?? Infinity, d.best_lap_ms));
  }
  const inMonth = (list) => newestFirst(list.filter((d) => localMonth(d.started_at) === m)).reverse();
  const list = inMonth(full);
  const gone = inMonth(notes);
  const all = [...list, ...gone];
  // One button for each day, circuit and kind, in the order driven.
  const buttons = new Map();
  for (const d of newestFirst(all).reverse()) {
    const day = Number(localDay(d.started_at).slice(8));
    const key = `${day} ${d.track_id} ${d.full_laps === undefined}`;
    if (!buttons.has(key)) buttons.set(key, { day, here: [] });
    buttons.get(key).here.push(d);
  }
  const lapsOf = (here) => here.reduce((sum, d) => sum + (d.full_laps ?? d.num_full_laps), 0);
  const cells = [...buttons.values()]
    .sort((a, b) => a.day - b.day || Date.parse(a.here[0].started_at) - Date.parse(b.here[0].started_at))
    .map(({ day, here }) => {
      const several = here.length > 1 ? `, ${here.length} drives` : "";
      const end = here[0].full_laps !== undefined ? ", deleted"
        : here.some((d) => bests.has(d.session_uid)) ? " new best" : "";
      return [day, `${here[0].track_name} ${gameName(here[0].game)} ${plural(lapsOf(here), "lap")}${several}${end}`];
    });
  const better = list.filter((d) => bests.has(d.session_uid));
  const word = plural(new Set(all.map((d) => localDay(d.started_at))).size, "day");
  return {
    title: !all.length ? "No driving in this month." : better.length ? `${plural(better.length, "new best lap")} in ${word} of driving.` : `${word} of driving.`,
    totals: !all.length ? [] : [
      `Driving ${minutes(all.reduce((sum, d) => sum + d.duration_s, 0))}`,
      `Drives ${all.length}`,
      `Full laps ${lapsOf(all)}`,
      `Circuits ${new Set(all.map((d) => d.track_id)).size}`,
    ],
    cells,
    better: better.map((d) => [d.track_name, dayShort(d.started_at), gameName(d.game), sessionType(d.session_type_name), d.car_type_name, String(d.num_full_laps), lapTime(d.best_lap_ms), "Open"].join(" ")),
  };
}

/** What Month shows now, in the same words. */
export async function shownMonth(k) {
  return {
    title: await k.text("main h1"),
    totals: await k.texts(".stats.totals > div"),
    cells: await k.tab.run(() => window.$$(".cal > div.on").flatMap((cell) =>
      [...cell.querySelectorAll("button")].map((b) => [Number(cell.firstElementChild.textContent), b.innerText.replace(/\s+/g, " ").trim()]))),
    better: await k.texts("main section.rule tbody tr"),
  };
}

export function sameMonth(got, want, what) {
  for (const part of ["title", "totals", "cells", "better"]) same(got[part], want[part], `${what}: ${part}`);
}

async function month(k) {
  const { tab, drives, api } = k;
  const full = drives.full; // the month hides drives without a full lap, as the list does

  await k.check("R9.1,R9.2", "4 months: totals, days and new best laps as the session answers give them", async () => {
    const notes = (await api.once("deleted-drives")).items;
    const months = [...new Set(full.map((d) => localMonth(d.started_at)))].sort();
    const four = [...months.slice(-3), "2000-01"];
    for (const m of four) {
      await k.go(`#/month/${m}`);
      sameMonth(await shownMonth(k), expectedMonth(full, notes, m), monthName(m));
    }
    return four.join(", ");
  });

  await k.check("R9.3", "a day with one drive opens it; with several, the driver chooses", async () => {
    const many = several(full);
    const counts = new Map();
    for (const d of full) {
      const key = `${localDay(d.started_at)}|${d.track_id}`;
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }
    const one = full.find((d) => counts.get(`${localDay(d.started_at)}|${d.track_id}`) === 1);
    const button = async (d) => {
      await k.go(`#/month/${localMonth(d.started_at)}`);
      await tab.click((day, track) => {
        const cell = window.$$(".cal > div.on").find((c) => Number(c.firstElementChild.textContent) === day);
        return [...cell.querySelectorAll("button.daydrive")].find((b) => b.innerText.startsWith(track));
      }, Number(localDay(d.started_at).slice(8)), d.track_name);
      await tab.settle(2);
    };
    if (one) {
      await button(one);
      await k.addressBecomes(/^#\/drive\//);
      same(await k.address(), `#/drive/${one.session_uid}`, "the only drive of a day");
    }
    if (!many) return "no day with several drives at one circuit";
    await button(many.drives[0]);
    must((await k.address()).startsWith("#/month/"), "a day with several drives opened one of them by itself");
    const rows = await k.texts("main td button[aria-label^='Open the drive']");
    same(rows.length, many.drives.length, "drives offered");
    await tab.click(() => window.$$("main td button[aria-label^='Open the drive']").at(-1));
    await k.addressBecomes(/^#\/drive\//);
    same(await k.address(), `#/drive/${many.drives.at(-1).session_uid}`, "the drive chosen");
  });
}

export async function homeChecks(context, k) {
  await home(k);
  await summary(k);
  await month(k);
}
