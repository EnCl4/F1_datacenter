// `times` (Q1, Q2), `replay` (Q3) and `look` (screenshots for Enzo). The first two run alone,
// in one tab, so that nothing else is measured with them.
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { kit } from "./kit.mjs";
import { lapToCheck } from "./traces.mjs";
import { must, notRun, sleep } from "./util.mjs";

const median = (values) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)];
const ms = (values) => `median ${Math.round(median(values))} ms (${values.map(Math.round).join(", ")})`;

/** What has to be on a page before it counts as shown. */
const SHOWN = {
  "After the drive": [".stats > div", "button.crow", "svg[data-chart='Lap times'] circle"],
  Lap: ["svg[data-chart='Speed'] path", "svg[data-map] [data-part=road][d]", "button.crow"],
  Car: ["svg g[role=button] text", "svg[data-chart='Lap time'] circle"],
  Home: [".wall > button path", ".last h1"],
  Race: [".srow", ".rc svg[data-chart] path"],
  Month: [".cal .daydrive", ".stats > div"],
};

/** From a change of the address until the page holds everything and has been drawn. */
const opening = (tab, hash, selectors) => tab.run((to, wanted) => new Promise((ok, no) => {
  const start = performance.now();
  location.hash = to;
  const look = () => {
    const main = document.querySelector("main");
    if (!window.__pending && !main.textContent.includes("Loading") && wanted.every((s) => main.querySelector(s))) {
      return requestAnimationFrame(() => setTimeout(() => ok(performance.now() - start)));
    }
    if (performance.now() - start > 15000) return no(new Error(`not shown after 15 s: ${to}`));
    requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
}), hash, selectors);

/**
 * From the event `type` until `done` holds and has been drawn. `act` makes the event; the
 * watch is set up first.
 */
async function reaction(tab, type, done, arg, act) {
  await tab.run((event, test, value) => {
    const holds = new Function(`return (${test})`)();
    window.__reaction = new Promise((ok, no) => {
      let start = null;
      document.addEventListener(event, (e) => (start = e.timeStamp), { capture: true, once: true });
      const armed = performance.now();
      const look = () => {
        if (start !== null && holds(value)) return requestAnimationFrame(() => setTimeout(() => ok(performance.now() - start)));
        if (performance.now() - armed > 8000) return no(new Error("nothing changed within 8 s"));
        requestAnimationFrame(look);
      };
      requestAnimationFrame(look);
    });
    return true;
  }, type, String(done), arg);
  await act();
  return tab.run(() => window.__reaction);
}

export async function times(context) {
  const { report, drives } = context;
  const drive = drives.longest;
  if (!drive || drive.num_full_laps < 50) {
    return report.line("not run", "Q1,Q2", "the library has no race of 50 laps or more");
  }
  const u = drive.session_uid;
  const k = await kit(context);
  const { tab } = k;
  const month = `#/month/${drive.started_at.slice(0, 7)}`;
  const hashes = { "After the drive": `#/drive/${u}`, Lap: `#/lap/${u}`, Car: `#/car/${u}`, Home: "#/", Race: `#/race/${u}`, Month: month };
  for (const [page, hash] of Object.entries(hashes)) {
    const bound = ["After the drive", "Lap", "Car"].includes(page);
    const run = async () => {
      const got = [];
      for (let i = 0; i < 5; i++) {
        // A page loaded anew: nothing of this drive is in its memory yet.
        await tab.send("Page.navigate", { url: "about:blank" });
        await tab.open(new URL("#/month/2000-01", context.url).href);
        got.push(await opening(tab, hash, SHOWN[page]));
      }
      return got;
    };
    if (bound) {
      await k.check("Q1", `${page} with ${drive.num_full_laps} laps is shown in at most 1 s`, async () => {
        const got = await run();
        must(median(got) <= 1000, ms(got));
        return ms(got);
      });
    } else if (report.wanted("info", page)) {
      const line = `info    -           ${page}: ${ms(await run())}; no limit is set`;
      report.lines.push(line);
      console.log(line);
    }
  }

  const lap = await lapToCheck(context.api, drive);
  const measure = async (what, bound, each) => {
    await k.check("Q2", `${what} in at most ${bound} ms`, async () => {
      const got = [];
      for (let i = 0; i < 5; i++) got.push(await each(i));
      must(median(got) <= bound, ms(got));
      return ms(got);
    });
  };
  const toLap = async () => {
    await k.go(`#/lap/${u}/${lap.lap_number}`);
    await sleep(800); // the map has stopped moving
  };
  await measure("selecting a part of the lap", 200, async (i) => {
    await toLap();
    const b = await tab.run(() => {
      const svg = document.querySelector('svg[data-chart="Speed"]');
      svg.scrollIntoView({ block: "center" });
      const r = svg.getBoundingClientRect();
      return { left: r.left + 52, width: r.width - 66, y: r.top + r.height / 2 };
    });
    const [from, to] = [b.left + b.width * (0.2 + i * 0.05), b.left + b.width * (0.45 + i * 0.05)];
    await tab.mouse("mouseMoved", from, b.y);
    await tab.mouse("mousePressed", from, b.y);
    await tab.mouse("mouseMoved", to, b.y, { buttons: 1 });
    return reaction(tab, "pointerup", () => Number(document.querySelector('svg[data-chart="Speed"]').getAttribute("aria-valuemin")) > 0, null,
      () => tab.mouse("mouseReleased", to, b.y));
  });
  for (const [what, charts] of [["switching the comparison off", 2], ["switching the comparison on", 3]]) {
    await measure(what, 200, async () => {
      await toLap();
      const flip = () => tab.click(() => document.querySelector(".lap-choice [role=switch]"));
      if (charts === 3) {
        await flip();
        await tab.ready();
        await sleep(800);
      }
      return reaction(tab, "click", (n) => document.querySelectorAll("main svg[data-chart]").length === n, charts, flip);
    });
  }
  await measure("changing between dark and light", 200, async () => {
    await toLap();
    const before = await tab.run(() => document.documentElement.dataset.theme);
    return reaction(tab, "click", (old) => document.documentElement.dataset.theme !== old, before,
      () => tab.click(() => document.querySelector("header .right button")));
  });
  await tab.run(() => localStorage.removeItem("rdc-theme"));
  await tab.close();
}

export async function replay(context) {
  const { report, drives, headless } = context;
  const drive = drives.longest ?? drives.race;
  const lap = drive && (await lapToCheck(context.api, drive));
  if (!lap) return report.line("not run", "Q3", "the library has no race with a counting lap");
  const k = await kit(context);
  const { tab } = k;
  await tab.send("Page.bringToFront");
  const note = headless ? "without a window: these numbers don't count" : "";
  for (const [what, extra] of [["against the best lap", ""], ["one lap alone", "&against=none"]]) {
    await k.check("Q3", `replay ${what}: at least 50 pictures a second, also in the slowest of 10 s`, async () => {
      await k.go(`#/lap/${lap.session_uid}/${lap.lap_number}?view=replay${extra}`);
      const slider = () => tab.run(() => Number(document.querySelector("input[data-part=slider]").value));
      await tab.set(() => document.querySelector("input[data-part=slider]"), "0");
      await k.press("main button.go", "Play");
      await sleep(500);
      const from = await slider();
      const got = await tab.run(() => new Promise((ok) => {
        const at = [];
        let start = null;
        const picture = (now) => {
          start ??= now;
          if (now - start >= 10000) return ok({ at: at.map((t) => t - start), hidden: document.hidden });
          at.push(now);
          requestAnimationFrame(picture);
        };
        requestAnimationFrame(picture);
      }));
      const to = await slider();
      await k.press("main button.go", "Pause");
      const perSecond = Array.from({ length: 10 }, (_, i) => got.at.filter((t) => t >= i * 1000 && t < (i + 1) * 1000).length);
      const average = got.at.length / 10;
      const values = `average ${average.toFixed(1)}, slowest second ${Math.min(...perSecond)} (${perSecond.join(" ")})`;
      must(!got.hidden, "the window was not visible");
      // One picture a second also with nothing moving: the browser is not drawing the window.
      if (Math.min(...perSecond) <= 2) {
        const idle = await tab.run(() => new Promise((ok) => {
          let pictures = 0;
          const picture = () => { pictures++; requestAnimationFrame(picture); };
          requestAnimationFrame(picture);
          setTimeout(() => ok(pictures), 2000);
        }));
        if (idle <= 4) notRun('the window was not being drawn (minimised, covered or the screen off): ' + values);
      }
      must(to - from > 200, `the car moved only ${Math.round(to - from)} m in 10 s; ${values}`);
      must(average >= 50 && Math.min(...perSecond) >= 50, values);
      return [values, note].filter(Boolean).join("; ");
    });
  }
  await tab.close();
}

export async function look(context) {
  const { report, drives, out } = context;
  const drive = drives.longest ?? drives.race;
  const u = drive.session_uid;
  const pages = [["home", "#/"], ["after-the-drive", `#/drive/${u}`], ["lap", `#/lap/${u}`], ["car", `#/car/${u}`], ["race", `#/race/${u}`], ["month", `#/month/${drive.started_at.slice(0, 7)}`]];
  await Promise.all(["light", "dark"].map(async (scheme) => {
    const k = await kit(context, { scheme });
    for (const [name, hash] of pages) {
      await k.check("All", `screenshot of ${name}, ${scheme}`, async () => {
        await k.go(hash);
        await sleep(800); // nothing on it is still moving
        // The whole page, as tall as it is.
        const tall = await k.tab.run(() => Math.max(900, document.documentElement.scrollHeight));
        await k.tab.size(1500, tall);
        await k.tab.settle(4);
        await sleep(200);
        const file = join(out, `${name}-${scheme}.png`);
        writeFileSync(file, await k.tab.screenshot());
        await k.tab.size(1500);
        return file;
      });
    }
    await k.tab.close();
  }));
}
