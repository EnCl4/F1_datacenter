// `use`: the notes of deleted drives on Month (feature 009, R7.4 to R7.9). The notes are
// invented, and written into a second copy of the library that is made and removed here.
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { audit } from "./audit.mjs";
import { kit } from "./kit.mjs";
import { python, serve, temporaryCopy } from "./library.mjs";
import { reach } from "./use_choose.mjs";
import {
  fromList, fromSummary, HOLD_LOCK, NOTE_STAYS, submit, typeName, WARNING,
} from "./use_delete.mjs";
import { expectedMonth, sameMonth, shownMonth } from "./use_home.mjs";
import {
  atEnd, clock, dayMonth, gameName, localDay, localMonth, minutes, monthName, must, notRun, plural, same,
  sessionType, sleep,
  tempFolder,
} from "./util.mjs";

const TRACKS = { 11: "Monza", 16: "Interlagos" };
const TYPES = { 10: "Race", 13: "Time Trial" };
const NONE = "No sessions recorded yet. Start the recorder, then drive.";
const BUSY = "New recordings are being processed. Try again when they are done.";
const WAITING = "Waiting for your choice in the recorder window.";
const DAMAGED = "The notes of deleted drives can't be read";

/** A note as the server answers it; `file` keeps only what the file holds. */
function note(uid, at, track, type, laps, seconds, name = TRACKS[track]) {
  return {
    session_uid: uid, started_at: new Date(at).toISOString(), track_id: track, session_type: type,
    duration_s: seconds, full_laps: laps, track_name: name, session_type_name: TYPES[type],
  };
}

function notesFile(data) {
  const path = join(data, "deleted_drives.json");
  return {
    write(notes) {
      writeFileSync(path, JSON.stringify(notes.map(({ track_name, session_type_name, ...kept }) => kept)), "utf8");
    },
    text: () => readFileSync(path, "utf8"),
    uids: () => JSON.parse(readFileSync(path, "utf8")).map((n) => n.session_uid),
    damage: (text) => writeFileSync(path, text, "utf8"),
    remove: () => rmSync(path, { force: true }),
  };
}

/** The invented notes around the drives of the library, and the month they are made for. */
function invented(drives) {
  const newest = [...drives.full].sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at));
  // An invented note has no name of its own, so it stands beside a drive of F1 23.
  const beside = newest.find((d) => (d.game ?? "f1_23") === "f1_23") ?? newest[0];
  const month = localMonth(beside.started_at);
  const [year, m] = month.split("-").map(Number);
  const driven = new Set(drives.full.map((d) => localDay(d.started_at)));
  const free = [];
  for (let day = 1; day <= 28 && free.length < 2; day++) {
    if (!driven.has(`${month}-${String(day).padStart(2, "0")}`)) free.push(day);
  }
  if (free.length < 2) return null;
  const at = (day, hour, monthIndex = m - 1, y = year) => new Date(y, monthIndex, day, hour, 5).getTime();
  const [fy, fm] = localMonth(newest.at(-1).started_at).split("-").map(Number);
  // Two months before the first drive: a month with a note only.
  const early = new Date(fy, fm - 3, 1);
  const beforeAll = at(5, 9, early.getMonth(), early.getFullYear());
  const next = Date.parse(beside.started_at) + 1000;
  return {
    month,
    early: localMonth(new Date(beforeAll).toISOString()),
    three: free[0],
    one: free[1],
    beside,
    notes: [
      note("900000000000000001", next, beside.track_id, 10, 7, 600, beside.track_name),
      note("900000000000000002", at(free[0], 9), 11, 10, 3, 100),
      note("900000000000000003", at(free[0], 10), 11, 10, 1, 200),
      note("900000000000000004", at(free[0], 11), 11, 13, 5, 5959.1),
      note("900000000000000005", at(free[1], 14), 16, 13, 1, 95),
      note("900000000000000006", beforeAll, 16, 10, 12, 1500),
    ],
    // The same drive as one in the library: only the drive is shown (R7.9).
    hidden: note(beside.session_uid, Date.parse(beside.started_at), beside.track_id, 10, 99, 9999, beside.track_name),
  };
}

/** Press the button of a day that starts with `text`. */
async function onDay(k, day, selector, text) {
  await k.tab.click((n, s, t) => {
    const cell = window.$$(".cal > div").find((c) => Number(c.firstElementChild?.textContent) === n);
    return [...(cell?.querySelectorAll(s) ?? [])].find((b) => b.innerText.startsWith(t));
  }, day, selector, text);
  await k.tab.settle(2);
}

/** A page as a fresh visit, with nothing kept from before. */
async function fresh(k, hash) {
  await k.go(hash);
  await k.tab.reload();
}

const focused = (k) => k.tab.run(() => {
  const e = document.activeElement;
  return {
    tag: e.tagName, text: e.innerText.replace(/\s+/g, " ").trim(), calendar: !!e.closest(".cal"),
    remove: e.dataset.remove ?? null,
  };
});
const windowOpen = (k) => k.tab.run(() => !!document.querySelector("dialog[open]"));
const windowShut = (k) => k.tab.until(() => !document.querySelector("dialog[open]"), [], "the window to close");

async function askRemove(k, uid) {
  await k.tab.click((u) => document.querySelector(`[data-remove="${u}"]`), uid);
  await k.tab.until(() => !!document.querySelector("dialog[open]"), [], "the question before removing");
}
const confirm = (k) => k.tab.click(() => window.$$("dialog button").find((b) => b.textContent === "Remove"));
const keepIt = async (k) => {
  await k.tab.click(() => window.$$("dialog button").find((b) => b.textContent === "Keep it"));
  await windowShut(k);
};

/** Contrast, sideways scrolling, cut texts and bad words, light and dark, 900 and 1500 px. */
async function looks(k, what) {
  for (const scheme of ["light", "dark"]) {
    await k.tab.emulate(scheme);
    for (const width of [900, 1500]) {
      await k.tab.size(width);
      await k.tab.settle(3);
      const found = await k.tab.run(audit, { bests: [], chosen: null });
      for (const key of ["contrast", "sideways", "cut", "words"]) {
        same(found[key], [], `${what}, ${scheme}, ${width} px: ${key}`);
      }
    }
  }
  await k.tab.emulate("light");
  const text = await k.text(await windowOpen(k) ? "dialog" : "main");
  must(!text.includes("—"), `${what}: there is an em dash`);
}

/** The recorder window says it is waiting for the answer, again every 2 s. */
function choosing(data) {
  const path = join(data, "recorder-status.json");
  const write = () => writeFileSync(path, JSON.stringify({
    state: "choosing", updated_at: Date.now() / 1000, since: Date.now() / 1000 - 60,
    loss_pct: 0, free_disk_gb: 100, message: null, session: null,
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

export async function notesChecks(context) {
  const { report, drives } = context;
  const WHAT = "notes of deleted drives (on a second copy)";
  if (context.url && context.readOnly) {
    return report.check("R7.4-R7.9", WHAT, () => notRun("with --url no notes can be written"));
  }
  const made = invented(drives);
  if (!made) return report.check("R7.4-R7.9", WHAT, () => notRun("the newest month has no two days without driving"));
  const copy = temporaryCopy(context.data, drives.all);
  const file = notesFile(copy.data);
  file.write([made.hidden, ...made.notes]);
  const server = await serve(context.app, copy.data);
  const health = await server.api("health");
  must(health.data_dir.toLowerCase().includes("rdc-delete-"), `the second server serves ${health.data_dir}`);
  const k = await kit({ ...context, url: server.url, api: server.api });
  const { tab } = k;
  const { month, notes } = made;
  const reset = () => file.write([made.hidden, ...notes]);
  const want = (list, m = month) => expectedMonth(drives.full, list, m);

  await k.check("R7.4,R7.5,R7.9", "a month with drives and notes: each note on its day, counted, dashed and called deleted", async () => {
    reset();
    await fresh(k, `#/month/${month}`);
    sameMonth(await shownMonth(k), want(notes), monthName(month));
    const borders = await tab.run(() => ({
      notes: window.$$(".cal .daynote").map((b) => [getComputedStyle(b).borderTopStyle, b.innerText.includes("deleted")]),
      drives: window.$$(".cal .daydrive").map((b) => [getComputedStyle(b).borderTopColor, b.innerText.includes("deleted")]),
    }));
    same(borders.notes, borders.notes.map(() => ["dashed", true]), "border and word of the notes");
    same(borders.notes.length, 3, "buttons of notes in the month");
    must(borders.drives.every(([colour, word]) => colour === "rgba(0, 0, 0, 0)" && !word), `a drive looks like a note: ${JSON.stringify(borders.drives)}`);
    await looks(k, "the month");
    return `${borders.notes.length} buttons of notes, ${borders.drives.length} of drives`;
  });

  await k.check("R7.5", "a month with a note only, before the first drive", async () => {
    reset();
    await fresh(k, `#/month/${month}`);
    for (let i = 0; i < 40 && !(await k.address()).endsWith(made.early); i++) await k.press("main button", "← Earlier month");
    same(await k.address(), `#/month/${made.early}`, "the earliest month");
    sameMonth(await shownMonth(k), want(notes, made.early), monthName(made.early));
    must(await tab.run(() => window.$$("main .head button")[0].disabled), "there is a month before it");
    await k.press("main button", "Later month →");
    must((await k.address()) !== `#/month/${made.early}`, "Later month went nowhere");
  });

  await k.check("R7.6", "no other page asks for the notes", async () => {
    reset();
    const uid = made.beside.session_uid;
    for (const hash of ["#/", `#/drive/${uid}`, `#/lap/${uid}`, `#/car/${uid}`, `#/race/${uid}`]) {
      await k.go(hash);
      tab.take();
      await tab.reload();
      must(!tab.requests.some((url) => url.includes("deleted-drives")), `${hash} asks for the notes`);
    }
  });

  await k.check("R7.7", "a note shows what it holds and a way out, and opens no summary", async () => {
    reset();
    await fresh(k, `#/month/${month}`);
    const address = await k.address();
    tab.take();
    await onDay(k, made.three, ".daynote", "Monza");
    const three = notes.slice(1, 4);
    const date = dayMonth(three[0].started_at);
    same(await k.text("main section.rule h2"), `Monza, ${gameName(three[0].game)}, ${date}: 3 deleted drives`, "the heading of the box");
    same(await k.texts("main section.rule tbody tr"), three.map((n) =>
      `${clock(n.started_at)} ${sessionType(n.session_type_name)} ${minutes(n.duration_s)} ${n.full_laps} Remove from the month`), "the rows");
    same(await k.address(), address, "the address");
    must(!tab.requests.some((url) => /\/sessions\/\d+/.test(url)), `it asked for a drive: ${tab.requests}`);
    same(await focused(k).then((f) => f.remove), three[0].session_uid, "the focus");
    await looks(k, "the box of notes");
    await onDay(k, made.three, ".daynote", "Monza");
    same(await k.count("main section.rule [data-remove]"), 0, "rows after pressing the button again");
  });

  await k.check("R7.8", "asked once: Keep it, Escape and Enter keep the note; Remove takes it away for good", async () => {
    reset();
    await fresh(k, `#/month/${month}`);
    const single = notes[4];
    await onDay(k, made.one, ".daynote", "Interlagos");
    const before = file.text();
    await askRemove(k, single.session_uid);
    const asked = await k.text("dialog");
    for (const part of ["Remove this note?", "It can't be brought back.", "Interlagos", "Keep it"]) {
      must(asked.includes(part), `the question lacks "${part}": ${asked}`);
    }
    same((await focused(k)).text, "Keep it", "the focus in the window");
    await looks(k, "the question");
    await k.keys("Enter");
    await windowShut(k);
    same((await focused(k)).remove, single.session_uid, "the focus after Keep it");
    await k.keys("Enter");
    await tab.until(() => !!document.querySelector("dialog[open]"), [], "the question opened with Enter");
    await k.keys("Escape");
    await windowShut(k);
    same(await k.count("main section.rule [data-remove]"), 1, "the box after Escape in the window");
    await askRemove(k, single.session_uid);
    await keepIt(k);
    same(file.text(), before, "the file after keeping");

    await askRemove(k, single.session_uid);
    const started = Date.now();
    await confirm(k);
    await tab.until((n) => window.$$(".cal .daynote").length === n, [2], "the note to leave the page", 3000);
    const took = Date.now() - started;
    await windowShut(k);
    const left = notes.filter((n) => n !== single);
    sameMonth(await shownMonth(k), want(left), "after removing");
    same(file.uids(), [made.hidden, ...left].map((n) => n.session_uid), "the file");
    await tab.until(() => !!document.activeElement.closest(".cal"), [], "the focus in the calendar", 2000);
    await tab.reload();
    sameMonth(await shownMonth(k), want(left), "after a reload");

    // One of several: the box stays, and the focus goes to the next one.
    await onDay(k, made.three, ".daynote", "Monza");
    await askRemove(k, notes[1].session_uid);
    await confirm(k);
    await tab.until(() => window.$$("[data-remove]").length === 2, [], "two notes left in the box");
    await tab.settle(2);
    same((await focused(k)).remove, notes[2].session_uid, "the focus after removing one of three");
    sameMonth(await shownMonth(k), { ...want(left.filter((n) => n !== notes[1])), better: await k.texts("main section.rule tbody tr") }, "with two left");

    // The only note of its month: nothing is left in the calendar, so the title gets the focus.
    await fresh(k, `#/month/${made.early}`);
    await onDay(k, 5, ".daynote", "Interlagos");
    await askRemove(k, notes[5].session_uid);
    await confirm(k);
    await tab.until(() => document.activeElement.tagName === "H1", [], "the focus on the title");
    same(await k.text("main h1"), "No driving in this month.", "the title");
    same(await k.address(), `#/month/${made.early}`, "the address");
    return `gone ${took} ms after the click`;
  });

  await k.check("R1.8", "keyboard: a month with notes, the box and the question", async () => {
    reset();
    await fresh(k, `#/month/${month}`);
    await reach(k);
    await k.focus(".daynote", "Monza");
    await k.keys("Enter");
    await tab.until(() => !!document.querySelector("[data-remove]"), [], "the box opened with Enter");
    await tab.settle(2);
    same((await focused(k)).remove, notes[1].session_uid, "the focus in the box");
    await reach(k);
    await k.focus("[data-remove]");
    await k.keys("Enter");
    await tab.until(() => !!document.querySelector("dialog[open]"), [], "the question opened with Enter");
    await reach(k);
    await k.keys("Escape");
    await windowShut(k);
    await k.keys("Escape");
    same(await k.count("[data-remove]"), 0, "the box after Escape");
    must((await focused(k)).text.startsWith("Monza"), "the focus did not go back to the note's button");
  });

  await k.check("R7.8", "while recordings are processed the note stays, and the reason is shown", async () => {
    reset();
    await fresh(k, `#/month/${month}`);
    await onDay(k, made.one, ".daynote", "Interlagos");
    const before = file.text();
    const held = await python(context.app, HOLD_LOCK, copy.data);
    try {
      await askRemove(k, notes[4].session_uid);
      await confirm(k);
      await tab.until(() => !!document.querySelector("dialog .error"), [], "the reason");
      same(await k.text("dialog .error"), BUSY, "the reason");
      same(file.text(), before, "the file");
      await keepIt(k);
    } finally {
      await held.release();
    }
  }, { allow: (e) => e.method === "DELETE" && e.status === 409 });

  await k.check("R7.3", "a damaged file of notes: the drives are shown with one sentence, and it is left alone", async () => {
    file.damage("[{");
    await fresh(k, `#/month/${month}`);
    must((await k.text("main .error"))?.startsWith(DAMAGED), `the sentence is missing: ${await k.text("main .error")}`);
    sameMonth(await shownMonth(k), want([]), "without the notes");
    same(file.text(), "[{", "the file");
    await looks(k, "the sentence");
  }, { allow: (e) => e.status === 500 && e.url?.includes("deleted-drives") });

  await k.check("R7.4,R7.11", "a drive deleted in the library: the window names the note, and it shows without a reload", async () => {
    // Written here without names, so it has to be a drive of F1 23.
    const f1 = drives.full.filter((x) => x !== made.beside && (x.game ?? "f1_23") === "f1_23");
    const d = f1.find((x) => x.num_full_laps < 6 && localMonth(x.started_at) === month) ?? f1[0];
    if (!d) notRun("no second drive with a full lap");
    // Deleting writes the note (design D9). Written here too, so that this checks the page
    // alone: it is hidden while the drive is in the library.
    const its = note(d.session_uid, Date.parse(d.started_at), d.track_id, 10, d.num_full_laps, d.duration_s, d.track_name);
    file.write([its]);
    const there = localMonth(d.started_at);
    await fresh(k, `#/month/${there}`);
    same(await k.count(".cal .daynote"), 0, "notes while the drive is in the library");
    await tab.hash(`#/drive/${d.session_uid}`);
    await k.press("main button", "Delete this drive");
    await tab.until(() => !!document.querySelector("dialog[open]"), [], "the delete window");
    must((await k.text("dialog")).includes(`${WARNING} ${NOTE_STAYS}`), `the window does not name the note: ${await k.text("dialog")}`);
    await typeName(k, d.track_name);
    await submit(k);
    await windowShut(k);
    await tab.hash(`#/month/${there}`);
    await tab.until(() => !!document.querySelector(".cal .daynote"), [], "the note of the deleted drive");
    // The server says what type the drive had; the note written here may say another.
    same(await k.texts(".cal .daynote"), [`${d.track_name} ${gameName(d.game)} ${plural(d.num_full_laps, "lap")}, deleted`], "the note");
    copy.restore(d);
  });

  await k.check("R7.11", "a drive without a full lap: the delete window doesn't promise a note", async () => {
    const d = drives.empty;
    if (!d) notRun("the library has no drive without a full lap");
    await fresh(k, `#/drive/${made.beside.session_uid}`);
    await fromList(k, d);
    const text = await k.text("dialog");
    must(text.includes(WARNING) && !text.includes("note"), `the window says: ${text}`);
    await keepIt(k);
  });

  await k.check("R7.4", "while the recorder window asks: the line says so, and after it the notes are read again", async () => {
    reset();
    await fresh(k, `#/month/${month}`);
    const stop = choosing(copy.data);
    try {
      await tab.until((t) => document.querySelector(".rec")?.innerText.includes(t), [WAITING], "the line at the top", 8000);
      await looks(k, "the waiting line");
      file.write([made.hidden, ...notes, note("900000000000000007", Date.parse(notes[4].started_at) + 60_000, 16, 13, 4, 300)]);
      await sleep(300);
      same(await k.count(".cal .daynote"), 3, "buttons of notes before the answer");
      same((await k.texts(".cal .daynote")).filter((t) => t.includes("2 drives")).length, 0, "nothing was read again yet");
    } finally {
      stop();
    }
    await tab.until(() => window.$$(".cal .daynote").some((b) => b.innerText.includes("2 drives")), [], "the new note", 9000);
  });

  await k.check("Q6", "1,000 notes: the month is shown in at most 1 s and counts them", async () => {
    const [year, m] = month.split("-").map(Number);
    const many = Array.from({ length: 1000 }, (_, i) => {
      // 100 in the month, the others in the 30 months before it.
      const at = new Date(year, m - 1 - (i < 100 ? 0 : 1 + (i % 30)), 1 + (i % 28), 1 + (i % 20), 7);
      return note(String(800000000000000000n + BigInt(i)), at.getTime(), i % 2 ? 11 : 16, i % 3 ? 10 : 13, 1 + (i % 9), 60 + i);
    });
    file.write(many);
    const times = [];
    for (let i = 0; i < 3; i++) {
      // A page loaded anew, so nothing is in its memory yet.
      await tab.send("Page.navigate", { url: "about:blank" });
      const start = Date.now();
      await tab.send("Page.navigate", { url: new URL(`#/month/${month}`, server.url).href });
      await tab.until(() => !!document.querySelector(".cal .daynote"), [], "the notes of the month");
      times.push(Date.now() - start);
      await tab.ready();
    }
    sameMonth(await shownMonth(k), want(many), "with 1,000 notes");
    await looks(k, "1,000 notes");
    const median = [...times].sort((a, b) => a - b)[1];
    must(median <= 1000, `median ${median} ms (${times.join(", ")})`);
    return `median ${median} ms from a page loaded anew`;
  });

  await tab.close();
  server.stop();
  await withoutDrives(context);
}

/** Every drive deleted: the notes are all the library has. */
async function withoutDrives(context) {
  const data = tempFolder("rdc-notes-");
  mkdirSync(join(data, "raw"));
  mkdirSync(join(data, "derived", "sessions"), { recursive: true });
  const file = notesFile(data);
  const server = await serve(context.app, data);
  const k = await kit({ ...context, url: server.url, api: server.api });
  const { tab } = k;

  await k.check("R7.4,R7.7,R7.8", "a library with no drive: no note, one note, and its removal", async () => {
    await fresh(k, "#/month");
    await tab.until((t) => document.querySelector("main").innerText.trim() === t, [NONE], "the sentence of an empty library");
    const only = note("900000000000000009", new Date(2026, 2, 14, 10, 30).getTime(), 11, 10, 1, 90);
    file.write([only]);
    await tab.reload();
    sameMonth(await shownMonth(k), expectedMonth([], [only], "2026-03"), "with one note");
    await k.go("#/");
    same(await k.text("main"), NONE, "Home");
    await k.go("#/month");
    await onDay(k, 14, ".daynote", "Monza");
    await askRemove(k, only.session_uid);
    await confirm(k);
    await tab.until(() => document.activeElement.tagName === "H1", [], "the focus on the title");
    same([await k.text("main h1"), await k.text("main .head p")], ["No driving in this month.", monthName("2026-03")], "the month stays");
    same(file.uids(), [], "the file");
    await tab.reload();
    await tab.until((t) => document.querySelector("main").innerText.trim() === t, [NONE], "the sentence after a reload");
  });

  await tab.close();
  server.stop();
}
