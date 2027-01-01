// `use`: the pages of two games (specs/012-assetto-corsa, R3 and R5). Most need a drive of
// Assetto Corsa with a full lap in the library; without one they are not run.
import { gameOf, must, notRun, same } from "./util.mjs";

export async function gameChecks(context, k) {
  const { tab, drives, api } = k;
  const assetto = drives.full.find((d) => gameOf(d) === "assetto_corsa");
  const need = () => assetto ?? notRun("the library has no drive of Assetto Corsa with a full lap");

  await k.check("012 R5.1", "each page of a drive of Assetto Corsa names its game", async () => {
    const d = need();
    for (const page of ["drive", "lap", "car", "race"]) {
      await k.go(`#/${page}/${d.session_uid}`);
      must((await k.picked())[1]?.startsWith("Assetto Corsa, "), `${page}: ${await k.picked()}`);
    }
  });

  await k.check("012 R5.2", "Home shows one game, and keeps the choice on the way back", async () => {
    if (new Set(drives.all.map(gameOf)).size < 2) notRun("the library has one game only");
    const circuits = (await api("circuits")).items;
    const names = (game) => circuits.filter((c) => gameOf(c) === game).map((c) => c.track_name);
    const shown = () => k.texts(".wall > button h2");
    await k.go("#/?game=assetto_corsa");
    same(await shown(), names("assetto_corsa"), "the circuits of Assetto Corsa");
    await k.press("main button", "F1 23");
    await k.addressBecomes(/game=f1_23/);
    same(await shown(), names("f1_23"), "the circuits of F1 23");
    await k.press("header nav a", "Month");
    await k.press("header nav a", "Home");
    same(await shown(), names("f1_23"), "back on Home");
  });

  await k.check("012 R5.3", "Home says how many drives wait for a later version", async () => {
    const { waiting = [] } = await api("status");
    await k.go("#/");
    const line = await k.text(".waiting");
    if (!waiting.length) {
      same(line, null, "a line although no drive waits");
      return "none waits";
    }
    must(/saved\. This version can't show (it|them) yet\.$/.test(line ?? ""), `the line: ${line}`);
    for (const w of waiting) must(line.includes(`${w.drives} `), `the line lacks ${w.drives}: ${line}`);
  });

  await k.check("012 R3.3,R3.8", "as many sector columns as the circuit has, and off track said of a pit lap too", async () => {
    const d = need();
    const { items } = await api.once(`sessions/${d.session_uid}/laps`);
    await k.go(`#/drive/${d.session_uid}?show=laps`);
    const sectors = (await k.texts("main th")).filter((t) => /^Sector \d+$/.test(t));
    same(sectors.length, Math.max(0, ...items.map((l) => l.sectors_ms?.length ?? 0)), "sector columns");
    const rows = await k.texts("main table tbody tr");
    for (const lap of items.filter((l) => l.exclusion_reason === "pit" && l.off_track_ms > 0)) {
      must(rows.some((row) => row.includes("Pit lap, off track")), `lap ${lap.lap_number} is not marked off track`);
    }
  });

  await k.check("012 R5.5,R5.6", "Car: no setup, fuel in litres, damage as yes or no, no brakes where there are none", async () => {
    const d = need();
    const { laps } = await api.once(`sessions/${d.session_uid}/car`);
    const lap = laps.find((l) => l.lap_number === d.best_lap_number) ?? laps[0];
    await k.go(`#/car/${d.session_uid}/${lap.lap_number}`);
    must(!(await k.texts("main button")).includes("Setup"), "there is a Setup button");
    if (lap.car_damage) {
      const word = lap.car_damage.some((v) => v > 0) ? "Damaged" : "No damage";
      same(await k.text(".car-damage"), `${word} on lap ${lap.lap_number}.`, "the damage");
    }
    if (lap.fuel_used_kg !== null) {
      await k.go(`#/car/${d.session_uid}/${lap.lap_number}?view=fuel`);
      same(await k.text("main h1"), `You used ${lap.fuel_used_kg.toFixed(2)} L of fuel on lap ${lap.lap_number}.`, "the fuel");
    }
    if (laps.every((l) => l.brake_max_fl === null)) {
      await k.go(`#/car/${d.session_uid}/${lap.lap_number}?show=brake`);
      same(await k.text("main h1"), "Brake temperature is not available for this car.", "the brakes");
    }
  });

  await k.check("012 R5.7", "a race of Assetto Corsa says that other cars aren't recorded", async () => {
    const d = drives.full.find((x) => gameOf(x) === "assetto_corsa" && x.session_category === "race");
    if (!d) notRun("the library has no race of Assetto Corsa");
    tab.take();
    await k.go(`#/race/${d.session_uid}`);
    must((await k.text("main")).includes("aren't recorded"), "the sentence is missing");
    must(!tab.requests.some((url) => url.endsWith("/race")), "it asked for the race");
  });
}
