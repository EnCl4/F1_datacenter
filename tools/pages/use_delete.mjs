// `use`: deleting drives (R12). Everything here happens on a second, temporary copy of the
// library that the tool makes and removes by itself, with its own library server.
import { chmodSync, closeSync, openSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { kit, pickedFor } from "./kit.mjs";
import { python, serve, temporaryCopy } from "./library.mjs";
import {
  atEnd, clock, dayLong, dayMonth, fail, lapTime, localMonth, must, notRun, plural, same, sessionType, sleep,
} from "./util.mjs";

export const WARNING = "The drive and its original recording are removed for good.";
export const NOTE_STAYS = "Only a note stays in the Month page: circuit, type, time and number of laps.";
const BUSY = "New recordings are being processed. Try again when they are done.";
const newestFirst = (drives) => [...drives].sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at));
const rowName = (d) => `Delete ${d.track_name}, ${sessionType(d.session_type_name)}, ${dayLong(d.started_at)} at ${clock(d.started_at)}`;
/** A refused delete is the one console error that belongs to these checks. */
const refused = (e) => e.method === "DELETE" && [400, 409, 500].includes(e.status);

const windowOpen = (tab) => tab.run(() => !!document.querySelector("dialog[open]"));
const waitClosed = (tab, ms = 15000) => tab.until(() => !document.querySelector("dialog[open]"), [], "the delete window to close", ms);

/** Open the list of drives, with those without a full lap. */
export async function openList(k) {
  if (!(await k.count(".plist"))) await k.press(".pick .sesb");
  await k.tab.until(() => !!document.querySelector(".plist .prow"), [], "the list of drives");
  const checked = await k.tab.run(() => document.querySelector(".filters input[type=checkbox]").checked);
  if (!checked) await k.tab.run(() => document.querySelector(".filters input[type=checkbox]").click());
  await k.tab.settle(2);
}

export async function fromList(k, d) {
  await openList(k);
  await k.tab.click((name) => window.$$("button").find((b) => b.getAttribute("aria-label") === name), rowName(d));
  await k.tab.until(() => !!document.querySelector("dialog[open]"), [], "the delete window");
}

export async function fromSummary(k, d) {
  await k.go(`#/drive/${d.session_uid}`);
  await k.press("main button", "Delete this drive");
  await k.tab.until(() => !!document.querySelector("dialog[open]"), [], "the delete window");
}

export async function typeName(k, text) {
  await k.tab.set(() => document.querySelector("#delete-name"), "");
  await k.tab.run(() => document.querySelector("#delete-name").focus());
  await k.tab.type(text);
  await k.tab.settle(2);
}

export const submit = (k) => k.tab.click(() => document.querySelector("dialog button[type=submit]"));
const submitOff = (k) => k.tab.run(() => document.querySelector("dialog button[type=submit]").disabled);
const keep = async (k) => {
  if (await windowOpen(k.tab)) await k.tab.click(() => window.$$("dialog button[type=button]")[0]);
  await waitClosed(k.tab);
};

/** What the server says when asked directly; the drive must survive unless it is deleted. */
async function ask(server, d, confirm) {
  const url = new URL(`api/sessions/${d.session_uid}${confirm === undefined ? "" : `?confirm=${encodeURIComponent(confirm)}`}`, server.url);
  const response = await fetch(url, { method: "DELETE" });
  const body = await response.json();
  return { status: response.status, ...body.error };
}

/** The recorder says it is recording this session, again every 2 s so it stays fresh. */
function recording(data, uid) {
  const path = join(data, "recorder-status.json");
  const write = () => writeFileSync(path, JSON.stringify({
    state: "recording", updated_at: Date.now() / 1000, since: Date.now() / 1000 - 60,
    loss_pct: 0, free_disk_gb: 100, message: null,
    session: { uid, track_id: 0, session_type: 10, current_lap: 3, started_late: false },
  }));
  write();
  const timer = setInterval(write, 2000);
  const stop = () => {
    clearInterval(timer);
    rmSync(path, { force: true });
  };
  atEnd(stop);
  return stop;
}

const SHARE = `
import sys, pyarrow.parquet as pq, pyarrow as pa
path, recording = sys.argv[1], sys.argv[2]
table = pq.read_table(path, partitioning=None)
i = table.schema.get_field_index("recording_id")
before = table.column(i)[0].as_py()
pq.write_table(table.set_column(i, table.schema.field(i), pa.array([recording], table.schema.field(i).type)), path)
print("ready", flush=True)
sys.stdin.read()
pq.write_table(table, path)
`;

export const HOLD_LOCK = `
import sys
from pathlib import Path
from rdc.config import Paths
from rdc.store.lock import write_lock
with write_lock(Paths(Path(sys.argv[1])), "the check of deleting"):
    print("ready", flush=True)
    sys.stdin.read()
`;

export async function deleteChecks(context) {
  const { report } = context;
  const WHAT = "deleting drives (on a second copy)";
  if (context.url && context.readOnly) {
    return report.check("R12.1-R12.6", WHAT, () => notRun("with --url nothing is deleted"));
  }
  const copy = temporaryCopy(context.data, context.drives.all);
  const server = await serve(context.app, copy.data);
  const health = await server.api("health");
  // Once more, before anything is deleted: this server must be the one on the second copy.
  must(health.data_dir.toLowerCase().includes("rdc-delete-"), `the second server serves ${health.data_dir}`);
  const k = await kit({ ...context, url: server.url, api: server.api }, {});
  const { tab } = k;
  const fresh = async () => (await server.api("sessions?limit=5000")).items;
  // Each drive is deleted once; the list says which are left.
  const used = new Set();
  const pick = async (test = () => true) => {
    const list = await fresh();
    const d = newestFirst(list).reverse().find((d) => !used.has(d.session_uid) && test(d, list));
    if (!d) notRun("no drive left to try this on");
    used.add(d.session_uid);
    return d;
  };

  for (const [from, open, what] of [["the list", fromList, "from the list of drives"], ["After the drive", fromSummary, "from After the drive"]]) {
    await k.check("R12.1,R12.2", `${what}: the warning, refused with a wrong name, deleted with the right one`, async () => {
      const d = await pick((d) => d.num_full_laps > 0 && d.num_full_laps < 6);
      if (from === "the list") await k.go(`#/drive/${context.drives.race.session_uid}`);
      await open(k, d);
      const text = await k.text("dialog");
      must(text.includes(d.num_full_laps ? `${WARNING} ${NOTE_STAYS}` : WARNING), `the warning is missing: ${text}`);
      must(text.includes(`Type ${d.track_name} to confirm`), `it does not ask for the name: ${text}`);
      must(text.includes(d.track_name) && text.includes(dayLong(d.started_at)) && text.includes(clock(d.started_at)), `it does not say which drive: ${text}`);
      must(await submitOff(k), "the button is on before anything is typed");
      await typeName(k, `${d.track_name.slice(0, -1)}`);
      must(await submitOff(k), "the button is on with a wrong name");
      await k.keys("Enter");
      await sleep(300);
      must(copy.present(d) && (await windowOpen(tab)), "Enter with a wrong name did something");
      for (const [confirm, code] of [[undefined, "confirmation_required"], ["Nowhere", "confirmation_mismatch"]]) {
        const answer = await ask(server, d, confirm);
        same([answer.status, answer.code], [400, code], `the server asked with ${confirm ?? "no name"}`);
      }
      must(copy.present(d), "a refused delete removed something");
      await typeName(k, ` ${d.track_name.toUpperCase()} `);
      must(!(await submitOff(k)), "the button is off with the right name");
      await submit(k);
      await waitClosed(tab);
      same(await k.text(".told"), `${d.track_name}, ${dayMonth(d.started_at)}, was deleted.`, "what is told");
      must(copy.gone(d), "the session folder or the recording is still there");
      must(!(await fresh()).some((x) => x.session_uid === d.session_uid), "the server still lists the drive");
    });
  }

  await k.check("R12.3,R12.4", "the fastest drive of a circuit, while chosen: gone everywhere in 1 s, marks worked out again", async () => {
    const before = await fresh();
    const key = (d) => `${d.track_id}|${d.session_type_name}|${d.formula}`;
    const fastest = (list, d) => list.filter((x) => x.track_id === d.track_id && x.best_lap_ms).sort((a, b) => a.best_lap_ms - b.best_lap_ms)[0];
    const d = await pick((d, list) => d.best_lap_ms && fastest(list, d).session_uid === d.session_uid &&
      list.filter((x) => key(x) === key(d) && x.best_lap_ms).length > 1);
    const left = before.filter((x) => x.session_uid !== d.session_uid);
    const chosen = newestFirst(left).find((x) => x.num_full_laps > 0);
    const second = fastest(left, d);
    // Home shows one game at a time, and keeps the one chosen.
    if (new Set(before.map((x) => x.game)).size > 1) await k.go(`#/?game=${d.game}`);
    await fromSummary(k, d);
    await typeName(k, d.track_name);
    const start = Date.now();
    await submit(k);
    await waitClosed(tab);
    await tab.click(() => window.$$("header nav a").find((a) => a.textContent === "Home"));
    await tab.ready();
    const card = () => tab.run((name) => window.$$(".wall > button").find((b) => b.querySelector("h2").textContent === name)?.innerText.replace(/\s+/g, " "), d.track_name);
    await tab.until((name, want) => window.$$(".wall > button").find((b) => b.querySelector("h2").textContent === name)?.innerText.includes(want),
      [d.track_name, second ? lapTime(second.best_lap_ms) : "–"], "Home without the deleted drive", 5000);
    const took = Date.now() - start;
    const here = left.filter((x) => x.track_id === d.track_id && x.num_full_laps > 0);
    must((await card()).includes(plural(here.length, "drive")), `the card of ${d.track_name} is "${await card()}", expected ${here.length} drives`);
    await tab.click(() => window.$$("header nav a").find((a) => a.textContent === "After the drive"));
    await tab.ready();
    same(await k.picked(), pickedFor(chosen), "the drive chosen after deleting the chosen one");
    await openList(k);
    const rows = await tab.run(() => window.$$(".plist .pw").map((row) => [row.querySelector(".prow").children[6]?.textContent ?? "", row.querySelector("button.s").getAttribute("aria-label")]));
    same(rows.length, left.length, "rows of the list");
    must(!rows.some(([, label]) => label === rowName(d)), "the list still has the drive");
    const best = new Map();
    for (const x of left.filter((x) => x.best_lap_ms)) best.set(key(x), Math.min(best.get(key(x)) ?? Infinity, x.best_lap_ms));
    same(rows.filter(([mark]) => mark).map(([, label]) => label).sort(),
      left.filter((x) => x.best_lap_ms && x.best_lap_ms === best.get(key(x))).map(rowName).sort(), "'Your best here' after deleting");
    const month = localMonth(d.started_at);
    await k.go(`#/month/${month}`);
    const notes = (await server.api("deleted-drives")).items;
    const inMonth = [...left.filter((x) => x.num_full_laps > 0), ...notes].filter((x) => localMonth(x.started_at) === month);
    if (inMonth.length) same((await k.texts(".stats.totals > div"))[1], `Drives ${inMonth.length}`, "the month's drives");
    must(took <= 1000, `it took ${took} ms from the click until Home showed it`);
    return `${took} ms`;
  });

  const refusal = async (d, expectation, hold) => {
    const release = await hold(d);
    try {
      await fromList(k, d);
      await typeName(k, d.track_name);
      await submit(k);
      await tab.until(() => !!document.querySelector("dialog .error"), [], "the reason in the window");
      const shown = await k.text("dialog .error");
      must(copy.present(d), "something was deleted");
      const answer = await ask(server, d, d.track_name);
      same([answer.status, answer.code], expectation.slice(0, 2), "the server's answer");
      same(shown, expectation[2] ?? answer.message, "the reason shown");
      must(copy.present(d), "something was deleted");
      await keep(k);
    } finally {
      await release();
    }
  };

  await k.check("R12.5", "a drive that is still recorded is not deleted, and the reason is shown", async () => {
    await k.go(`#/drive/${context.drives.race.session_uid}`);
    await refusal(await pick((d) => d.num_full_laps > 0), [409, "session_recording"], async (d) => recording(copy.data, d.session_uid));
  }, { allow: refused });
  await k.check("R12.5", "a drive whose recording holds another drive is not deleted", async () => {
    await k.go(`#/drive/${context.drives.race.session_uid}`);
    const d = await pick((d) => d.num_full_laps > 0);
    const other = (await fresh()).find((x) => x.session_uid !== d.session_uid && !used.has(x.session_uid));
    await refusal(d, [409, "shared_recording"], async () => {
      const held = await python(context.app, SHARE, join(copy.session(other), "session.parquet"), d.recording_id);
      return () => held.release();
    });
  }, { allow: refused });
  await k.check("R12.5", "nothing is deleted while recordings are processed, and the reason is shown", async () => {
    await k.go(`#/drive/${context.drives.race.session_uid}`);
    await refusal(await pick((d) => d.num_full_laps > 0), [409, "busy", BUSY], async () => {
      const held = await python(context.app, HOLD_LOCK, copy.data);
      return () => held.release();
    });
  }, { allow: refused });
  await k.check("R12.5", "a file in use: nothing is deleted, and the reason is shown", async () => {
    await k.go(`#/drive/${context.drives.race.session_uid}`);
    await refusal(await pick((d) => d.num_full_laps > 0), [500, "delete_failed"], async (d) => {
      const file = openSync(join(copy.session(d), "laps.parquet"), "r");
      return () => closeSync(file);
    });
  }, { allow: refused });
  await k.check("R12.6", "what could not be removed is listed", async () => {
    await k.go(`#/drive/${context.drives.race.session_uid}`);
    const d = await pick((d) => d.num_full_laps > 0);
    chmodSync(copy.raw(d), 0o444); // Windows refuses to remove a read-only file
    await fromList(k, d);
    await typeName(k, d.track_name);
    await submit(k);
    await tab.until(() => !!document.querySelector("dialog .error"), [], "the list in the window");
    const lists = await tab.run(() => window.$$("dialog .error ul").map((ul) => [ul.previousElementSibling.textContent, [...ul.children].map((li) => li.textContent)]));
    const left = readdirSync(join(copy.data, "raw")).filter((name) => name.startsWith(d.recording_id));
    must(left.length, "the read-only recording was removed: this check shows nothing");
    same(lists.map(([title]) => title), ["Removed", "Left behind"], "the two lists");
    same(lists[1][1].map((p) => p.split(/[\\/]/).at(-1)), left, "what is left behind");
    must(lists[0][1].some((p) => p.includes(d.session_uid)), `the removed session folder is not listed: ${lists[0][1]}`);
    same(await k.text("dialog button[type=button]"), "Close", "the button of the window");
    must(await submitOff(k), "the button to delete is still on");
    await keep(k);
    await openList(k);
    must(!(await k.tab.run((name) => window.$$("button").some((b) => b.getAttribute("aria-label") === name), rowName(d))), "the drive is still in the list");
    for (const name of left) {
      chmodSync(join(copy.data, "raw", name), 0o666);
      rmSync(join(copy.data, "raw", name)); // in the temporary copy, so the drive can be restored
    }
  }, { allow: refused });

  await repeats(context, k, copy, server, fresh);
  await tab.close();
  server.stop();
}

/**
 * Delete drive after drive, while the recorder's state and the processing are asked at the
 * same time: in earlier tests the window stayed on "Deleting…" about 1 time in 80.
 */
async function repeats(context, k, copy, server, fresh) {
  const { tab } = k;
  await k.check("R12.3", "drive after drive, with the state being asked all the time: the window always closes", async () => {
    const stopRecording = recording(copy.data, "1");
    let asking = true;
    let asked = 0;
    let slowest = 0;
    const poll = (async () => {
      while (asking) {
        const at = Date.now();
        await server.api("status").catch(() => {});
        slowest = Math.max(slowest, Date.now() - at);
        asked++;
        await sleep(50);
      }
    })();
    const originals = context.drives.all.filter((d) => d.recording_id);
    let deletes = 0;
    let longest = 0;
    let rounds = 0;
    const end = Math.max(context.started + 60_000, Date.now() + 20_000);
    try {
      while (Date.now() < end) {
        const here = new Set((await fresh()).map((d) => d.session_uid));
        const missing = originals.filter((d) => !here.has(d.session_uid));
        if (missing.length || !rounds) {
          for (const d of originals) if (!copy.present(d)) copy.restore(d);
          await tab.reload();
          rounds++;
        }
        await k.go(`#/drive/${context.drives.race.session_uid}`);
        await openList(k);
        // All drives but the chosen one, without opening the page again in between.
        for (const d of originals.filter((d) => d.session_uid !== context.drives.race.session_uid)) {
          if (Date.now() >= end) break;
          await tab.click((name) => window.$$("button").find((b) => b.getAttribute("aria-label") === name), rowName(d));
          await tab.until(() => !!document.querySelector("dialog[open]"), [], "the delete window");
          await typeName(k, d.track_name);
          const at = Date.now();
          await submit(k);
          try {
            await tab.until(() => !document.querySelector("dialog[open]") || !!document.querySelector("dialog .error"), [], "the delete window to close", 15_000);
          } catch {
            await keepEvidence(context, k, server, d, deletes + 1, { asked, slowest });
            fail(`delete ${deletes + 1} stayed on "Deleting…" for 15 s; the drive is ${copy.gone(d) ? "gone" : "still there"}; see stuck-delete files in ${context.out}`);
          }
          if (await windowOpen(tab)) fail(`delete ${deletes + 1} was refused: "${await k.text("dialog .error")}"`);
          longest = Math.max(longest, Date.now() - at);
          deletes++;
          must(copy.gone(d), `delete ${deletes}: the window closed but files are left`);
        }
      }
    } finally {
      asking = false;
      await poll;
      stopRecording();
    }
    return `${deletes} deletes, longest ${longest} ms; state asked ${asked} times, slowest ${slowest} ms`;
  });
}

async function keepEvidence(context, k, server, drive, number, polling) {
  const file = join(context.out, `stuck-delete-${number}`);
  const at = Date.now();
  const health = await server.api("health").catch((e) => ({ error: e.message }));
  const evidence = {
    drive: drive.session_uid, number, polling, healthAnsweredInMs: Date.now() - at, health,
    stillListed: (await server.api("sessions?limit=5000").catch(() => ({ items: [] }))).items.some((d) => d.session_uid === drive.session_uid),
    network: k.tab.network, window: await k.tab.run(() => document.querySelector("dialog")?.outerHTML).catch((e) => e.message),
  };
  writeFileSync(`${file}.json`, JSON.stringify(evidence, null, 1), "utf8");
  writeFileSync(`${file}-server.log`, server.log(), "utf8");
  writeFileSync(`${file}.png`, await k.tab.screenshot().catch(() => Buffer.alloc(0)));
}
