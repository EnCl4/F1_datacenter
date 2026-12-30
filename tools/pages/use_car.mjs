// `use`: the Car page (R8), against /car, /laps, /trace and /setups.
import { byMetre, traceOf } from "./traces.mjs";
import { lapTime, localDay, must, notRun, plural, same, sessionType } from "./util.mjs";

const WHEELS = [["fl", "Front left"], ["fr", "Front right"], ["rl", "Rear left"], ["rr", "Rear right"]];
// The value of the drawing, per design: average, average, highest, average, and wear at the end.
const METRICS = [
  ["core", "Core temperature", "°C", 0, (car, lap, w) => car[`tyre_inner_avg_${w}`], "tyre_inner"],
  ["surface", "Surface temperature", "°C", 0, (car, lap, w) => car[`tyre_surface_avg_${w}`], "tyre_surface"],
  ["brake", "Brake peak", "°C", 0, (car, lap, w) => car[`brake_max_${w}`], "brake"],
  ["pressure", "Pressure", "psi", 1, (car, lap, w) => car[`pressure_avg_${w}`], "pressure"],
  ["wear", "Wear", "%", 0, (car, lap, w) => lap[`tyre_wear_${w}`], null],
];
const written = (value, digits) => (value === null || value === undefined ? "–" : Math.abs(value).toFixed(digits));
const constant = (values) => {
  const known = values.filter((v) => v !== null && v !== undefined);
  return known.length > 1 && known.every((v) => Math.abs(v - known[0]) < 0.001);
};

/** The laps the car page follows: those with a lap time. */
async function carOf(api, drive) {
  const [car, laps] = await Promise.all([api.once(`sessions/${drive.session_uid}/car`), api.once(`sessions/${drive.session_uid}/laps`)]);
  const lapOf = new Map(laps.items.map((l) => [l.lap_number, l]));
  return { shown: car.laps.filter((r) => lapOf.get(r.lap_number)?.lap_time_ms), lapOf };
}

/** Walk a chart by lap with the arrow keys and read what it says at each. */
async function walkLaps(k, title, count) {
  await k.tab.run((t) => document.querySelector(`main svg[data-chart="${t}"]`).focus(), title);
  const said = () => k.tab.run(() => document.activeElement.getAttribute("aria-valuetext"));
  for (let i = 0; i < count; i++) await k.tab.key("ArrowLeft");
  const all = [await said()];
  for (let i = 1; i < count; i++) {
    await k.tab.key("ArrowRight");
    all.push(await said());
  }
  await k.tab.key("Escape");
  return all;
}

/** Where the band of the chosen lap stands in a chart: the same in two charts of one lap axis. */
const lapAxis = (k, title) => k.tab.run((t) => {
  const r = document.querySelector(`main svg[data-chart="${t}"] > rect`).getBoundingClientRect();
  return [Math.round(r.left), Math.round(r.width)];
}, title);

export async function carChecks(context, k) {
  const { drives, api, tab } = k;

  await k.check("R8.1,R8.2,R8.3", "each value of each tyre on the drawing, lap by lap and around the lap, on a race and a time trial", async () => {
    const done = [];
    for (const drive of [drives.race, drives.trial]) {
      const { shown, lapOf } = await carOf(api, drive);
      const u = drive.session_uid;
      const row = shown.find((r) => r.lap_number !== drive.best_lap_number) ?? shown[0];
      const lap = row.lap_number;
      for (const [metric, name, unit, digits, value, channel] of METRICS) {
        const where = `${drive.track_name} ${sessionType(drive.session_type_name)}, lap ${lap}, ${name}`;
        await k.go(`#/car/${u}/${lap}?show=${metric}`);
        const series = WHEELS.map(([w]) => shown.map((r) => value(r, lapOf.get(r.lap_number), w)));
        const fixed = series.every((s) => constant(s) || s.every((v) => v === null || v === undefined)) && series.some(constant);
        const chart = `${name}, lap by lap`;
        const has = await k.count(`main svg[data-chart="${chart}"]`);
        if (fixed) {
          must(!has, `${where}: the value never changes, but there is a chart of it`);
          must((await k.text("main h1")).startsWith("The game kept") || metric === "wear", `${where}: the headline is "${await k.text("main h1")}"`);
          done.push(`${metric} fixed`);
          continue;
        }
        const tyres = await tab.run(() => window.$$("main svg g[role=button]").map((g) => {
          const r = g.querySelector("text").getBoundingClientRect();
          return { said: g.getAttribute("aria-label"), texts: [...g.querySelectorAll("text")].map((t) => t.textContent), x: r.x, y: r.y };
        }));
        same(tyres.length, 4, `${where}: tyres on the drawing`);
        same(await k.count("main svg [data-tyre]"), 4, `${where}: wheels of the car`);
        WHEELS.forEach(([w, tyre], i) => {
          const want = written(value(row, lapOf.get(lap), w), digits);
          same(tyres[i].texts.slice(0, 2), [tyre, want], `${where}: ${tyre}`);
          must(tyres[i].said.startsWith(`${tyre} tyre: ${want} ${unit}`), `${where}: ${tyre} is said as "${tyres[i].said}"`);
        });
        const [fl, fr, rl, rr] = tyres;
        must(fl.x < fr.x && rl.x < rr.x && fl.y < rl.y && fr.y < rr.y, `${where}: the tyres are not placed as on a car`);
        // Every lap of the drive for one value, so that the chart is read once in full.
        const count = metric === "core" || drive === drives.trial ? shown.length : 1;
        if (has && count > 1) {
          const said = await walkLaps(k, chart, shown.length);
          shown.forEach((r, i) => {
            must(said[i].startsWith(`Lap ${r.lap_number}: `), `${where}: the chart says "${said[i]}" at lap ${r.lap_number}`);
            for (const [w, tyre] of WHEELS) {
              const v = value(r, lapOf.get(r.lap_number), w);
              const want = `${tyre} ${v === null || v === undefined ? "no data" : written(v, digits)}`;
              must(said[i].includes(want), `${where}: at lap ${r.lap_number} the chart says "${said[i]}", expected "${want}"`);
            }
          });
          const times = await walkLaps(k, "Lap time", shown.length);
          same(times, shown.map((r) => `Lap ${r.lap_number}: ${lapTime(lapOf.get(r.lap_number).lap_time_ms)}`), `${where}: the lap times`);
          same(await lapAxis(k, chart), await lapAxis(k, "Lap time"), `${where}: the place of the chosen lap in the two charts`);
          const [above, below] = await tab.run((t) => [t, "Lap time"].map((c) => document.querySelector(`main svg[data-chart="${c}"]`).getBoundingClientRect().top), chart);
          must(above < below, `${where}: the chart is not above the lap times`);
        }
        if (channel) {
          await tab.click(() => window.$$("main svg g[role=button]")[1]);
          await tab.settle(3);
          await tab.ready();
          const trace = await traceOf(api, { session_uid: u, lap_number: lap });
          const values = byMetre(trace.channels.distance_m, trace.channels[`${channel}_fr`]).filter((v) => !Number.isNaN(v));
          const around = await k.text(".car-around");
          const [low, high] = [Math.min(...values), Math.max(...values)].map((v) => written(v, digits));
          if (low === high) must(around.includes(`front right`) && around.includes(`stayed at ${low} ${unit}`), `${where}: around the circuit it says "${around.slice(0, 120)}"`);
          else {
            must(around.startsWith(`Around lap ${lap}: front right`), `${where}: around the circuit it says "${around.slice(0, 120)}"`);
            must(around.includes(`from ${low} to ${high} ${unit} during the lap`), `${where}: the range around the lap is not ${low} to ${high} ${unit}: "${around.slice(0, 200)}"`);
            const inside = await tab.run(() => window.$$(".car-around svg[data-chart], .car-around svg[data-map]").length);
            same(inside, 3, `${where}: the circuit and two charts around the lap`);
          }
        }
      }
    }
    return done.join(", ");
  });

  await k.check("R8.4", "the Bahrain time trial of 19 December: one sentence about the tyre temperature, no chart", async () => {
    const drive = drives.all.find((d) => /Bahrain|Sakhir/.test(d.track_name) && d.session_category === "time_trial" &&
      localDay(d.started_at).slice(5) === "12-19" && d.num_full_laps > 0);
    if (!drive) notRun("the library has no Bahrain time trial of 19 December");
    const { shown, lapOf } = await carOf(api, drive);
    for (const [metric, name, unit, , value] of METRICS.slice(0, 2)) {
      const all = WHEELS.flatMap(([w]) => shown.map((r) => value(r, lapOf.get(r.lap_number), w)));
      must(all.every((v) => v === all[0]), `${name} does change in that drive`);
      await k.go(`#/car/${drive.session_uid}?show=${metric}`);
      same(await k.text("main h1"), `The game kept every tyre at ${written(all[0], 0)} ${unit} in this drive.`, `${name}: the sentence`);
      same(await k.count(`main svg[data-chart="${name}, lap by lap"], .car-around svg`), 0, `${name}: charts of it`);
    }
  });

  await k.check("R8.5", "fuel used and battery charge of each lap, on a race and a time trial", async () => {
    const done = [];
    for (const drive of [drives.race, drives.trial]) {
      const { shown, lapOf } = await carOf(api, drive);
      const u = drive.session_uid;
      const row = shown.find((r) => r.lap_number !== drive.best_lap_number) ?? shown[0];
      const where = `${drive.track_name} ${sessionType(drive.session_type_name)}`;
      await k.go(`#/car/${u}/${row.lap_number}?view=fuel`);
      const used = shown.map((r) => r.fuel_used_kg);
      const spent = used.some((v) => v > 0);
      const headline = !spent && used.some((v) => v !== null) ? "This drive used no fuel."
        : row.fuel_used_kg === null ? `The fuel used on lap ${row.lap_number} isn't known.`
          : `You used ${row.fuel_used_kg.toFixed(2)} kg of fuel on lap ${row.lap_number}.`;
      same(await k.text("main h1"), headline, `${where}: the headline`);
      const chart = async (title, values, digits) => {
        const known = values.filter((v) => v !== null);
        const has = await k.count(`main svg[data-chart="${title}"]`);
        if (!known.length || constant(known)) return must(!has, `${where}: "${title}" is drawn though it never changes`);
        must(has, `${where}: there is no chart "${title}"`);
        const said = await walkLaps(k, title, shown.length);
        const got = said.map((t) => /: (?:[^:]* )?([-−]?[\d.]+|no data)$/.exec(t)?.[1] ?? t);
        same(got, values.map((v) => (v === null ? "no data" : (v < 0 ? "−" : "") + Math.abs(v).toFixed(digits))), `${where}: "${title}" lap by lap`);
        done.push(title);
      };
      if (spent) await chart("Fuel used", used, 2);
      const charge = shown.map((r) => r.ers_end_mj);
      const levels = [...shown.map((r) => r.ers_start_mj), ...charge];
      if (constant(levels)) must((await k.text("main")).includes(`The game kept the battery at ${levels.find((v) => v !== null).toFixed(1)} MJ`), `${where}: no sentence for a battery that never changes`);
      else await chart("Battery at the end of the lap", charge, 1);
      const times = await walkLaps(k, "Lap time", shown.length);
      same(times, shown.map((r) => `Lap ${r.lap_number}: ${lapTime(lapOf.get(r.lap_number).lap_time_ms)}`), `${where}: the lap times`);
    }
    return `${done.length} charts`;
  });

  await k.check("R8.7", "both setups of the drive with their laps, the drives that share them, and every difference", async () => {
    const drive = drives.twoSetups;
    if (!drive) notRun("the library has no drive with two setups");
    const runs = (await api("setups")).items;
    // Named as the design says: the setup of most drives is A; of equals, the one driven first.
    const found = new Map();
    for (const run of runs) {
      const setup = found.get(run.setup_id) ?? { id: run.setup_id, values: run.values, uids: new Set() };
      setup.uids.add(run.session_uid);
      found.set(run.setup_id, setup);
    }
    const first = (s) => drives.all.filter((d) => s.uids.has(d.session_uid)).map((d) => d.started_at).sort()[0];
    const named = [...found.values()].sort((a, b) => b.uids.size - a.uids.size || first(a).localeCompare(first(b)) || a.id.localeCompare(b.id));
    named.forEach((s, i) => (s.name = `Setup ${String.fromCharCode(65 + i)}`));
    const mine = runs.filter((r) => r.session_uid === drive.session_uid).sort((a, b) => a.from_lap - b.from_lap);
    const ofBest = named.find((s) => s.id === (mine.find((r) => drive.best_lap_number >= r.from_lap && drive.best_lap_number <= r.to_lap) ?? mine.at(-1)).setup_id);
    await k.go(`#/car/${drive.session_uid}?view=setup`);
    same(await k.text("main h1"), `${ofBest.name}, used in ${plural(ofBest.uids.size, "drive")}.`, "the headline");
    const changed = await k.text(".car-changed p");
    for (const run of mine) {
      const name = named.find((s) => s.id === run.setup_id).name;
      const laps = run.from_lap === run.to_lap ? `lap ${run.from_lap}` : `laps ${run.from_lap} to ${run.to_lap}`;
      must(changed.includes(`${name} on ${laps}`), `the change of setup reads "${changed}", expected "${name} on ${laps}"`);
    }
    const digits = (field) => (/camber/.test(field) || /tyre_pressure/.test(field) ? 1 : /toe/.test(field) ? 2 : 0);
    const show = (s, field) => (s.values[field] < 0 ? "−" : "") + Math.abs(s.values[field]).toFixed(digits(field));
    const fields = Object.keys(ofBest.values).filter((f) => f !== "fuel_load");
    const sharing = async (setup, what) => {
      const want = new Map();
      for (const d of drives.all.filter((d) => setup.uids.has(d.session_uid))) {
        const key = `${d.track_name}|${sessionType(d.session_type_name)}|${d.car_type_name}`;
        want.set(key, (want.get(key) ?? 0) + 1);
      }
      const rows = await tab.run(() => window.$$(".car-setup .rule tbody tr").map((r) => [...r.children].slice(0, 4).map((c) => c.textContent)));
      same(rows.map((r) => `${r[0]}|${r[1]}|${r[2]}: ${r[3]}`).sort(), [...want].map(([key, n]) => `${key}: ${n}`).sort(), `${what}: the drives that share the setup`);
    };
    await sharing(ofBest, ofBest.name);
    const trial = named.find((s) => s.id !== ofBest.id && drives.all.some((d) => s.uids.has(d.session_uid) && /Interlagos|Brazil|Paulo/.test(d.track_name)));
    const others = [...new Set(mine.map((r) => r.setup_id))].filter((id) => id !== ofBest.id).map((id) => named.find((s) => s.id === id));
    for (const other of [...others, trial].filter(Boolean)) {
      await k.press(".car-compare button", `${other.name} (`);
      const differ = fields.filter((f) => ofBest.values[f] !== other.values[f]);
      must((await k.texts("main h2")).includes(`${differ.length} of ${fields.length} settings are different`), `against ${other.name}: ${await k.texts("main h2")}, expected ${differ.length} of ${fields.length}`);
      const rows = await tab.run(() => window.$$("tr[data-setting]").map((r) => [r.dataset.setting, ...[...r.children].slice(1).map((c) => c.textContent)]));
      same(rows.map((r) => r[0]).sort(), [...fields].sort(), "the settings listed");
      for (const [field, a, b, mark] of rows) {
        same([a, b, mark], [show(ofBest, field), show(other, field), differ.includes(field) ? "differs" : ""], `${field} against ${other.name}`);
      }
    }
    if (!trial) return "no setup used at Interlagos";
    return `${others.length} of this drive and one of Interlagos`;
  });
}
