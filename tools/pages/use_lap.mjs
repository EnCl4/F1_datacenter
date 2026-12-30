// `use`: the Lap page (R5) and its replay (R7).
import { byMetre, clockOf, lapToCheck, traceOf } from "./traces.mjs";
import { clock, dayLong, lapTime, must, notRun, same, sessionType, signedSeconds, zoneDiff } from "./util.mjs";

const DIFFERENCE = "Time against best lap";
const near = (got, want, by, what) => must(Math.abs(got - want) <= by, `${what}: ${got}, expected ${Math.round(want * 100) / 100} (± ${by})`);

/** Everything a check asks the whole Lap page about. */
const look = (k) => k.tab.run(() => {
  const charts = window.$$("main svg[data-chart]").map((svg) => ({
    title: svg.dataset.chart,
    from: Number(svg.getAttribute("aria-valuemin")),
    to: Number(svg.getAttribute("aria-valuemax")),
    metre: Number(svg.dataset.metre),
    lines: svg.querySelectorAll("g[fill=none] > path:not([stroke-dasharray])").length,
    dashed: svg.querySelectorAll("g[fill=none] > path[stroke-dasharray]").length,
    filled: svg.querySelectorAll("g[fill=none] > path[fill]:not([fill=none])[opacity='0.55']").length,
  }));
  const map = document.querySelector("main svg[data-map]");
  const layer = map?.querySelector("g");
  const path = (part) => (layer?.querySelector(`[data-part=${part}]`)?.getAttribute("d") ?? "");
  const width = (part) => Number(layer?.querySelector(`[data-part=${part}]`)?.getAttribute("stroke-width"));
  return {
    charts,
    map: map && {
      title: map.dataset.map, metre: Number(map.dataset.metre), faded: Number(layer.getAttribute("opacity")),
      loss: path("loss").split("M").length - 1, gain: path("gain").split("M").length - 1, lossWidth: width("loss"), gainWidth: width("gain"),
    },
    rows: window.$$("button.crow").map((row) => Number(row.children[0].textContent.replace("Zone ", ""))),
    conditions: document.querySelector(".lap-conditions")?.innerText.replace(/\s+/g, " ") ?? "",
    part: document.querySelector(".two b.r")?.parentElement.innerText.replace(/\s+/g, " ") ?? "",
  };
});

/** Bring a chart into view and give its box and the metres it shows. */
const box = (k, title) => k.tab.run((t) => {
  const svg = document.querySelector(`main svg[data-chart="${t}"]`);
  svg.scrollIntoView({ block: "center" });
  const r = svg.getBoundingClientRect();
  return {
    left: r.left, y: r.top + r.height / 2, width: r.width,
    from: Number(svg.getAttribute("aria-valuemin")), to: Number(svg.getAttribute("aria-valuemax")),
  };
}, title);
/** Where a metre is in a chart: 52 px of room at the left, 14 at the right. */
const xOf = (b, metre) => b.left + 52 + ((metre - b.from) / (b.to - b.from)) * (b.width - 14 - 52);
const metreOf = (k, title) => k.tab.run((t) => Number(document.querySelector(`main svg[data-chart="${t}"]`).dataset.metre), title);

async function point(k, title, metre) {
  const b = await box(k, title);
  await k.tab.mouse("mouseMoved", xOf(b, metre), b.y);
  await k.tab.settle(2);
}

/** Press at one metre, drag to another and let go; gives the metres the chart took. */
async function drag(k, title, from, length) {
  const { tab } = k;
  const b = await box(k, title);
  const perMetre = (b.width - 66) / (b.to - b.from);
  await tab.mouse("mouseMoved", xOf(b, from), b.y);
  await tab.mouse("mousePressed", xOf(b, from), b.y);
  const start = await metreOf(k, title);
  let x = xOf(b, start + length);
  let got = start;
  for (let i = 0; i < 6; i++) {
    await tab.mouse("mouseMoved", x, b.y, { buttons: 1 });
    got = await metreOf(k, title);
    if (Math.abs(got - start - length) <= 4) break;
    x += (start + length - got) * perMetre;
  }
  await tab.mouse("mouseReleased", x, b.y);
  await tab.settle(3);
  await tab.ready();
  return [start, got];
}

const header = (k, title) => k.tab.run((t) => [...document.querySelector(`main svg[data-chart="${t}"]`).parentElement.querySelectorAll("[data-value]")]
  .map((e) => e.textContent), title);
const partOf = async (k) => /from=(\d+)&to=(\d+)/.exec(await k.address())?.slice(1).map(Number) ?? null;

/** Laps of a circuit that can be compared with, from the server. */
const lapsAt = async (api, drive) => (await api.once(`laps?track_id=${drive.track_id}`)).items.filter((l) => l.has_trace && l.lap_time_ms);

export async function lapChecks(context, k) {
  const { drives, api, tab } = k;
  const drive = drives.race;
  const lap = await lapToCheck(api, drive);
  const u = drive.session_uid;
  const plain = `#/lap/${u}/${lap.lap_number}`;
  const zonesOf = (from, to) => lap.zones.filter((z) => z.slowest_m >= from && z.slowest_m <= to).map((z) => z.number);
  const compare = await api.once(`compare?lap=${u}:${lap.lap_number}&reference=${lap.best.session_uid}:${lap.best.lap_number}`);
  const gap = byMetre(compare.gap.distance_m, compare.gap.gap_ms);
  const gapIn = (from, to) => {
    while (from < to && Number.isNaN(gap[from])) from++;
    while (to > from && Number.isNaN(gap[to])) to--;
    return gap[to] - gap[from];
  };

  await k.check("R5.1,R5.2", "comparing: total and largest loss as text, both laps in 4 charts and on the map", async () => {
    await k.go(plain);
    const total = compare.lap.lap_time_ms - compare.reference.lap_time_ms;
    const worst = [...lap.values].sort((a, b) => (b.loss_ms ?? -Infinity) - (a.loss_ms ?? -Infinity))[0];
    must(worst.loss_ms >= 30, "the lap chosen for this has no loss");
    same(await k.text("main h1"), `${signedSeconds(total, 3)} s. Biggest loss: zone ${worst.number}, ${zoneDiff(worst.loss_ms)} s.`, "the headline");
    const got = await look(k);
    same(got.charts.map((c) => c.title), [DIFFERENCE, "Speed", "Throttle up, brake down"], "the charts");
    same([got.charts[0].lines, got.charts[1].lines, got.charts[1].dashed], [1, 1, 1], "lines: difference, speed of this lap, speed of the reference");
    same([got.charts[2].filled, got.charts[2].dashed], [2, 2], "throttle and brake: filled for the lap, dashed for the reference");
    must(got.map.loss && got.map.gain, `the map shows ${got.map.loss} stretches of loss and ${got.map.gain} of gain`);
    const traces = [await traceOf(api, lap), await traceOf(api, lap.best)];
    for (const metre of [700, 2400]) {
      await point(k, "Speed", metre);
      const m = await metreOf(k, "Speed");
      const speed = traces.map((t) => byMetre(t.channels.distance_m, t.channels.speed_kph)[m]);
      same(await header(k, "Speed"), speed.map((v) => `${Math.round(v)} km/h`), `speeds at ${m} m`);
      same((await header(k, DIFFERENCE)).at(-1), `${signedSeconds(gap[m], 2)} s`, `the difference at ${m} m`);
    }
    near(gap.filter((v) => !Number.isNaN(v)).at(-1), total, 100, "the difference at the end of the lap against the total");
  });

  await k.check("R1.4", "the map while comparing: lost stretches are thicker than gained ones", async () => {
    await k.go(plain);
    const { map } = await look(k);
    must(map.loss && map.gain && map.lossWidth >= 2 * map.gainWidth, `widths ${map.lossWidth} (lost) and ${map.gainWidth} (gained)`);
  });

  await k.check("R5.3", "pointing at a chart or the map marks the same metre everywhere", async () => {
    await k.go(plain);
    const b = await box(k, "Speed");
    const apart = [];
    for (const share of [0.1, 0.35, 0.6, 0.85]) {
      const want = Math.round(b.from + share * (b.to - b.from));
      await point(k, "Speed", want);
      const got = await look(k);
      const all = [...got.charts.map((c) => c.metre), got.map.metre];
      near(got.charts[1].metre, want, 12, "the metre under the mouse");
      apart.push(Math.max(...all) - Math.min(...all));
      // The mark's line stands where that metre is in the chart.
      const marks = await tab.run(() => window.$$("main svg[data-chart]").map((svg) =>
        [Number([...svg.querySelectorAll(":scope > line")].at(-1).getAttribute("x1")), svg.getBoundingClientRect().width]));
      for (const [i, [x, width]] of marks.entries()) {
        const c = got.charts[i];
        near(x, 52 + ((c.metre - c.from) / (c.to - c.from)) * (width - 66), 2, `the mark of "${c.title}" at ${c.metre} m`);
      }
    }
    // And the reverse: point at the map, where its dot was for a metre.
    for (const share of [0.2, 0.7]) {
      const want = Math.round(b.from + share * (b.to - b.from));
      await point(k, "Speed", want);
      const dot = await tab.run(() => {
        document.querySelector("main svg[data-map]").scrollIntoView({ block: "center" });
        const r = document.querySelector("svg[data-map] [data-dot]").getBoundingClientRect();
        return [r.x + r.width / 2, r.y + r.height / 2];
      });
      await tab.run(() => document.querySelector("main svg[data-chart]").focus());
      await k.keys("ArrowRight", 3, { shift: true });
      await tab.run(() => document.querySelector("main svg[data-map]").scrollIntoView({ block: "center" }));
      const again = await tab.run(() => window.scrollY);
      await tab.mouse("mouseMoved", dot[0], dot[1]);
      await tab.settle(2);
      const got = await look(k);
      near(got.map.metre, want, 5, `the metre after pointing at the map (scroll ${again})`);
      apart.push(Math.max(...got.charts.map((c) => c.metre), got.map.metre) - Math.min(...got.charts.map((c) => c.metre), got.map.metre));
    }
    must(Math.max(...apart) <= 5, `the marks are up to ${Math.max(...apart)} m apart`);
  });

  const alone = async (what) => {
    const got = await look(k);
    same(got.charts.map((c) => c.title), ["Speed", "Throttle up, brake down"], `${what}: the charts`);
    same([got.charts[0].lines, got.charts[0].dashed, got.charts[1].filled, got.charts[1].dashed], [1, 0, 2, 0], `${what}: one line per chart`);
    same(got.conditions.includes("Conditions"), false, `${what}: conditions of a comparison shown`);
    must(/brake/i.test(got.map.title) && /throttle/i.test(got.map.title), `${what}: the map is titled "${got.map.title}"`);
    must(got.map.loss && got.map.gain, `${what}: the map shows ${got.map.loss} braking and ${got.map.gain} full throttle stretches`);
    must(!(await k.text("main h1")).includes("against"), `${what}: the headline still compares`);
  };

  await k.check("R5.4,R5.5", "'My best lap' shows it alone; the comparison off shows one lap with braking and throttle", async () => {
    await k.go(plain);
    await k.press(".lap-choice button", "My best lap");
    same(await k.address(), `#/lap/${u}/${lap.best.lap_number}`, "the address of the best lap");
    await alone("the best lap");
    await k.press(".lap-choice button", "My best lap");
    same(await k.address(), plain, "the address after pressing it again");
    await k.press(".lap-choice [role=switch]");
    must((await k.address()).includes("against=none"), "the switch left the address as it was");
    await alone("comparison off");
    same(await k.text("main h1"), `${lapTime(compare.lap.lap_time_ms)}. Lap ${lap.lap_number} on its own.`, "the headline of a lap alone");
    await k.press(".lap-choice [role=switch]");
    same((await look(k)).charts.length, 3, "charts after switching it on again");
  });

  await k.check("R5.6,R5.7,R5.9", "selecting under 64 m does nothing; more narrows all, with the time of the part; back in one action", async () => {
    await k.go(plain);
    const whole = (await look(k)).charts[0];
    const short = await drag(k, "Speed", 1500, 48);
    must(short[1] - short[0] < 64, `the drag meant to be short was ${short[1] - short[0]} m`);
    same(await partOf(k), null, `the part after selecting ${short[1] - short[0]} m`);
    const ways = {
      "the button": () => k.press("main button", "Show the whole lap"),
      "a double click": async () => {
        const b = await box(k, "Speed");
        for (const clickCount of [1, 2]) {
          await tab.mouse("mousePressed", b.left + b.width / 2, b.y, { clickCount });
          await tab.mouse("mouseReleased", b.left + b.width / 2, b.y, { clickCount });
        }
      },
      Escape: async () => {
        await tab.run(() => document.querySelector("main svg[data-chart]").focus());
        await k.keys("Escape");
      },
    };
    let n = 0;
    for (const [length, back] of [[68, "the button"], [600, "a double click"], [600, "Escape"]]) {
      const [from, to] = await drag(k, "Speed", 1500, length);
      must(to - from >= 64, `the drag of ${length} m was ${to - from} m`);
      same(await partOf(k), [from, to], `the part in the address after selecting ${to - from} m`);
      await new Promise((ok) => setTimeout(ok, 800)); // the map moves for 0.6 s
      const got = await look(k);
      for (const c of got.charts) same([c.from, c.to], [from, to], `the metres of "${c.title}"`);
      near(got.map.faded, 0.35, 0.02, "the rest of the circuit fades: opacity");
      same(got.rows.sort((a, b) => a - b), zonesOf(from, to), "the zones listed");
      must(got.part.startsWith(`${signedSeconds(gapIn(from, to), 2)} s in this part: ${from} to ${to} m`), `the part reads "${got.part}", expected ${signedSeconds(gapIn(from, to), 2)} s`);
      await ways[back]();
      await tab.settle(3);
      same(await partOf(k), null, `the part after going back with ${back}`);
      same((await look(k)).charts.map((c) => [c.from, c.to]), [0, 1, 2].map(() => [whole.from, whole.to]), `the charts after ${back}`);
      n++;
    }
    await k.press(".lap-choice [role=switch]");
    const [from, to] = await drag(k, "Speed", 1500, 600);
    const times = clockOf(await traceOf(api, lap));
    const seconds = ((times.ms(to) - times.ms(from)) / 1000).toFixed(2);
    const got = await look(k);
    must(got.part.startsWith(`${seconds} s in this part: ${from} to ${to} m`), `with the comparison off the part reads "${got.part}", expected ${seconds} s`);
    return `${n} ways back`;
  });

  await k.check("R5.8", "another lap of the drive keeps the selected part", async () => {
    await k.go(`${plain}?from=1500&to=2100`);
    const other = (await api.once(`sessions/${u}/zones`)).laps.find((l) => l.counts && l.lap_number !== lap.lap_number && l.lap_number !== lap.best.lap_number);
    await tab.set(() => document.querySelector(".lap-choice select"), String(other.lap_number));
    await k.addressBecomes(new RegExp(`/${other.lap_number}\\b`));
    same(await partOf(k), [1500, 2100], "the part in the address");
    same((await look(k)).charts.map((c) => [c.from, c.to]), [0, 1, 2].map(() => [1500, 2100]), "the metres of the charts");
  });

  await k.check("R5.10", "unrolled, 10 places of the map stand above the same places of the chart", async () => {
    let worst = 0;
    for (const hash of [plain, `${plain}?from=1500&to=2600`]) {
      await k.go(hash);
      const map = () => tab.run(() => document.querySelector("svg[data-map]").getBoundingClientRect().height);
      const tall = await map();
      await k.press("main button", "Unroll the lap");
      await new Promise((ok) => setTimeout(ok, 900));
      must((await map()) < tall, "the map did not unroll");
      const b = await box(k, "Speed");
      for (let i = 0; i < 10; i++) {
        await point(k, "Speed", b.from + ((i + 0.5) / 10) * (b.to - b.from));
        const [dot, mark, shown] = await tab.run(() => {
          const svg = document.querySelector('main svg[data-chart="Speed"]');
          const d = document.querySelector("svg[data-map] [data-dot]");
          const r = d.getBoundingClientRect();
          return [r.x + r.width / 2, svg.getBoundingClientRect().left + Number([...svg.querySelectorAll(":scope > line")].at(-1).getAttribute("x1")), d.getAttribute("display")];
        });
        if (shown === "none") continue; // a place the recording lacks
        worst = Math.max(worst, Math.abs(dot - mark));
      }
      await k.press("main button", "Roll it back up");
    }
    must(worst <= 3, `the map and the chart are up to ${worst.toFixed(1)} px apart`);
    return `at most ${worst.toFixed(1)} px`;
  });

  await k.check("R5.11", "a lap of another drive and car type as the reference, with what differs", async () => {
    const other = (await lapsAt(api, drive)).find((l) => l.car_type_name !== drive.car_type_name && l.session_uid !== u);
    if (!other) notRun("no lap of another car type at this circuit");
    await k.go(plain);
    await k.press(".lap-choice button", "Compare with…");
    const label = `Another lap of ${sessionType(other.session_type_name)}, ${dayLong(other.started_at)}, ${clock(other.started_at)}`;
    await tab.until((l) => window.$$("main select").some((s) => s.getAttribute("aria-label") === l), [label], `the list of laps "${label}"`);
    await tab.set((l) => window.$$("main select").find((s) => s.getAttribute("aria-label") === l), String(other.lap_number), label);
    await k.addressBecomes(/against=/);
    same(await k.address(), `${plain}?against=${other.session_uid}:${other.lap_number}`, "the address");
    const answer = await api.once(`compare?lap=${u}:${lap.lap_number}&reference=${other.session_uid}:${other.lap_number}`);
    must((await k.text("main h1")).startsWith(`${signedSeconds(answer.lap.lap_time_ms - answer.reference.lap_time_ms, 3)} s.`), `the headline: ${await k.text("main h1")}`);
    const got = await look(k);
    must(got.conditions.includes(`Car type ${answer.context.lap.car_type_name} against ${answer.context.reference.car_type_name}`), `the conditions: ${got.conditions}`);
    const names = {
      session_type_name: "Session type", formula: "Car type", assists_summary: "Assists", tyre: "Tyre", tyre_age_laps: "Tyre age",
      fuel_in_tank_start: "Fuel at the start", weather_name: "Weather", track_temp_c: "Track temperature", ai_difficulty: "AI difficulty",
    };
    for (const field of answer.context.differs) must(got.conditions.includes(`${names[field]} `), `"${names[field]}" differs but is not said`);
    same(got.charts[1].dashed, 1, "the reference in the speed chart");
    return `${answer.context.differs.length} conditions differ`;
  });
}

// --- the replay ---------------------------------------------------------------------------

const slider = (k) => k.tab.run(() => Number(document.querySelector("input[data-part=slider]").value));
const seek = (k, metre) => k.tab.set(() => document.querySelector("input[data-part=slider]"), String(Math.round(metre)));
const play = (k) => k.press("main button.go", "Play");
const pause = async (k) => {
  if ((await k.text("main button.go")) === "Pause") await k.press("main button.go", "Pause");
};

/** What the replay shows now. Places are in the picture's own pixels. */
const scene = (k) => k.tab.run(() => {
  const part = (name) => document.querySelector(`main [data-part="${name}"]`);
  const stage = part("stage").getBoundingClientRect();
  const place = (name) => {
    const element = part(name);
    if (!element || element.getAttribute("display") === "none") return null;
    const found = /translate\(([-\d.]+) ([-\d.]+)\)/.exec(element.getAttribute("transform") ?? "");
    return found && [Number(found[1]), Number(found[2])];
  };
  const boxes = window.$$("main .hud").map((e) => {
    const r = e.getBoundingClientRect();
    return [r.left - stage.left, r.top - stage.top, r.right - stage.left, r.bottom - stage.top];
  });
  return {
    big: part("big").textContent, words: part("words").textContent,
    size: [stage.width, stage.height], boxes,
    you: place("car"), them: part("their-car") ? place("their-car") : undefined, arrow: place("arrow"),
  };
});

export async function replayChecks(context, k) {
  const { drives, api, tab } = k;
  const drive = drives.race;
  const lap = await lapToCheck(api, drive);
  const u = drive.session_uid;
  const plain = `#/lap/${u}/${lap.lap_number}`;
  const hash = `#/lap/${u}/${lap.lap_number}?view=replay`;
  const mine = clockOf(await traceOf(api, lap));

  await k.check("R7.1", "the lap runs at 0.25, 0.5, 1 and 2 times real speed", async () => {
    await k.go(hash);
    const got = [];
    for (const speed of [0.25, 0.5, 1, 2]) {
      await k.press("main button", `${speed}×`);
      await seek(k, 300);
      await play(k);
      const [a, b] = await tab.run(() => new Promise((ok) => {
        const metre = () => Number(document.querySelector("input[data-part=slider]").value);
        const picture = () => new Promise((done) => requestAnimationFrame((at) => done([at, metre()])));
        (async () => {
          await new Promise((done) => setTimeout(done, 300));
          const first = await picture();
          await new Promise((done) => setTimeout(done, 4000));
          ok([first, await picture()]);
        })();
      }));
      await pause(k);
      const rate = (mine.ms(b[1]) - mine.ms(a[1])) / (b[0] - a[0]);
      got.push(`${speed}×: ${rate.toFixed(3)}`);
      near(rate, speed, speed * 0.05, `lap time per real time at ${speed}×`);
    }
    return got.join(", ");
  });

  await k.check("R7.2", "laps 0.1 s, 2 s and 15 s apart: both cars or the arrow, the gap in seconds and metres", async () => {
    const own = (await api.once(`sessions/${u}/zones`)).laps.map((l) => l.lap_number);
    const all = await lapsAt(api, drive);
    const times = new Map(all.filter((l) => l.session_uid === u && own.includes(l.lap_number)).map((l) => [l.lap_number, l]));
    const done = [];
    for (const want of [100, 2000, 15000]) {
      let pair = null;
      let off = Infinity;
      for (const a of times.values()) {
        for (const b of all) {
          if (a.lap_number === b.lap_number && b.session_uid === u) continue;
          const away = Math.abs(Math.abs(a.lap_time_ms - b.lap_time_ms) - want);
          if (away < off) [pair, off] = [[a, b], away];
        }
      }
      const [a, b] = pair;
      const apart = a.lap_time_ms - b.lap_time_ms;
      const what = `lap ${a.lap_number} against one ${(apart / 1000).toFixed(2)} s apart`;
      must(off < want * 0.5 + 100, `${what}: no pair of laps about ${want / 1000} s apart`);
      await k.go(`#/lap/${u}/${a.lap_number}?view=replay&against=${b.session_uid}:${b.lap_number}`);
      const [first, second] = [clockOf(await traceOf(api, { session_uid: u, lap_number: a.lap_number })), clockOf(await traceOf(api, b))];
      for (const share of [0.3, 0.7, 0.995]) {
        const metre = Math.round(share * Math.min(first.last, second.last));
        await seek(k, metre);
        const got = await scene(k);
        const gap = first.ms(metre) - second.ms(metre);
        near(Number(got.big.replace(" s", "")), Math.abs(gap) / 1000, 0.011, `${what}, at ${metre} m: the seconds`);
        if (Math.abs(gap) >= 5) {
          const found = /^(?:(\d+) m )?(behind|ahead of) /.exec(got.words);
          must(found, `${what}: the words are "${got.words}"`);
          same(found[2], gap > 0 ? "behind" : "ahead of", `${what}, at ${metre} m: the side`);
          const way = Math.abs(second.metre(first.ms(metre)) - metre);
          if (found[1]) near(Number(found[1]), way, 8, `${what}, at ${metre} m: the metres between the cars`);
          else must(way < 3, `${what}, at ${metre} m: no metres, though the cars are ${way.toFixed(0)} m apart`);
        } else must(got.words.startsWith("level with"), `${what}: the words are "${got.words}"`);
        const [width, height] = got.size;
        const inside = ([x, y]) => x >= 0 && x <= width && y >= 0 && y <= height;
        const hidden = ([x, y]) => got.boxes.some(([l, t, r, b2]) => x > l && x < r && y > t && y < b2);
        must(got.you && inside(got.you), `${what}: your car is not in the picture`);
        must((got.them && inside(got.them) && !hidden(got.them)) || (got.arrow && inside(got.arrow)),
          `${what}, at ${metre} m: neither the other car nor the arrow to it can be seen (${JSON.stringify({ them: got.them, arrow: got.arrow, size: got.size })})`);
      }
      done.push((apart / 1000).toFixed(2));
    }
    return `${done.join(" s, ")} s apart`;
  });

  await k.check("R7.3", "one lap alone: one car, and its lap time", async () => {
    await k.go(`${hash}&against=none`);
    const got = await scene(k);
    same([got.them, await k.count("main [data-part=car]"), await k.count("main [data-part^=their-]")], [undefined, 1, 0], "cars in the picture");
    const trace = await traceOf(api, lap);
    same(got.words, `of ${lapTime(trace.lap_time_ms)}`, "the words");
    for (const share of [0.25, 0.8]) {
      const metre = Math.round(share * mine.last);
      await seek(k, metre);
      same((await scene(k)).big, lapTime(mine.ms(metre)), `the time at ${metre} m`);
    }
  });

  await k.check("R7.4", "'Watch it' replays the zone's part, over and over until that is switched off", async () => {
    const data = await api.once(`sessions/${u}/zones`);
    const own = data.laps.find((l) => l.lap_number === lap.lap_number).zones;
    const worst = [...own].sort((a, b) => (b.loss_ms ?? -Infinity) - (a.loss_ms ?? -Infinity))[0].number;
    const chosen = [data.zones.find((z) => z.number === worst), data.zones.filter((z) => z.number !== worst).at(-1)];
    const button = () => tab.run(() => window.__byText("main button", "Repeat this part")?.getAttribute("aria-pressed") ?? null);
    const range = () => tab.run(() => {
      const s = document.querySelector("input[data-part=slider]");
      return [Number(s.min), Number(s.max), Math.round(Number(s.value))];
    });
    for (const zone of chosen) {
      await k.go(`${plain}?view=zones&zone=${zone.number}`);
      await k.press("main button", "Watch it");
      // The close look of a zone: from 350 m before its slowest point to 270 m after it, inside the zone.
      const [from, to] = [Math.max(zone.start_m, zone.slowest_m - 350), Math.min(zone.end_m, zone.slowest_m + 270)].map(Math.round);
      const where = `zone ${zone.number}`;
      must((await k.address()).includes("view=replay"), `${where}: 'Watch it' left the address at ${await k.address()}`);
      same(await partOf(k), [from, to], `${where}: the part in the address`);
      same(await range(), [from, to, from], `${where}: the slider's first and last metre, and where it stands`);
      same(await button(), "true", `${where}: 'Repeat this part' pressed`);
      const brake = own.find((z) => z.number === zone.number).brake_start_m;
      must(brake === null || (brake >= from && brake <= to), `${where}: the braking point at ${brake} m is outside ${from} to ${to} m`);

      await k.press("main button", "2×");
      await seek(k, to - 70);
      await play(k);
      const seen = [];
      for (const end = Date.now() + 3000; Date.now() < end; await new Promise((ok) => setTimeout(ok, 50))) seen.push(await slider(k));
      await pause(k);
      const outside = seen.filter((m) => m < from - 1 || m > to + 1);
      must(!outside.length, `${where}: repeating ${from} to ${to} m, the car went to ${outside[0]} m`);
      must(seen.some((m, i) => i && m < seen[i - 1] - (to - from) / 2), `${where}: it did not start over within 3 s`);

      await k.press("main button", "Repeat this part");
      same(await button(), "false", `${where}: 'Repeat this part' after pressing it`);
      await seek(k, to - 70);
      await play(k);
      await tab.until(() => document.querySelector("main button.go").textContent === "Play", [], `${where}: the replay to stop at the end`, 8000);
      near(await slider(k), to, 1, `${where}: where it stopped`);
      await new Promise((ok) => setTimeout(ok, 500));
      near(await slider(k), to, 1, `${where}: where it is half a second later`);
    }
    return `zones ${chosen.map((z) => z.number).join(" and ")}`;
  });

  await k.check("R6.2", "braking marks in the replay: where /zones says, none for null, none of the reference alone", async () => {
    // A lap with a zone where it has no braking point, so that "none for null" is seen.
    let without = null;
    for (const d of [drive, ...drives.full]) {
      const found = (await api.once(`sessions/${d.session_uid}/zones`)).laps.find((l) =>
        l.zones.some((z) => z.brake_start_m === null) && l.zones.some((z) => z.brake_start_m !== null));
      if (!found) continue;
      without = { drive: d, number: found.lap_number };
      break;
    }
    const second = (await api.once(`sessions/${u}/zones`)).laps.find((l) =>
      l.counts && l.lap_number !== lap.lap_number && l.lap_number !== lap.best.lap_number);
    const cases = [
      { drive, number: lap.lap_number },
      { drive, number: lap.lap_number, against: { session_uid: u, lap_number: second.lap_number } },
      { drive, number: lap.lap_number, against: "none" },
      ...(without ? [without, { ...without, against: "none" }] : []),
    ];
    const marks = () => tab.run(() => [...document.querySelector("main [data-part=marks]").children].map((r) => {
      const found = /translate\(([-\d.]+) ([-\d.]+)\)/.exec(r.getAttribute("transform") ?? "");
      return { side: r.getAttribute("fill") === "var(--me)" ? "you" : "them", at: found && [Number(found[1]), Number(found[2])] };
    }));
    let nulls = 0;
    let total = 0;
    for (const { drive: d, number, against } of cases) {
      const other = typeof against === "object" ? `${against.session_uid}:${against.lap_number}` : null;
      const data = await api.once(`sessions/${d.session_uid}/zones${other ? `?reference=${other}` : ""}`);
      const alone = against === "none" || (!other && data.reference.session_uid === d.session_uid && data.reference.lap_number === number);
      const query = against === "none" ? "&against=none" : other ? `&against=${other}` : "";
      await k.go(`#/lap/${d.session_uid}/${number}?view=replay${query}`);
      const [low, high] = await tab.run(() => {
        const s = document.querySelector("input[data-part=slider]");
        return [Number(s.min), Number(s.max)];
      });
      const said = {
        you: data.laps.find((l) => l.lap_number === number).zones.map((z) => z.brake_start_m),
        them: alone ? [] : data.reference_zones.map((z) => z.brake_start_m),
      };
      const where = `lap ${number} of ${d.session_uid}${against === "none" ? " alone" : other ? ` against ${other}` : ""}`;
      for (const side of ["you", "them"]) {
        nulls += said[side].filter((m) => m === null).length;
        const want = said[side].filter((m) => m !== null && m >= low && m <= high);
        same((await marks()).filter((m) => m.side === side).length, want.length, `${where}: marks of ${side === "you" ? "this lap" : "the reference"}`);
        for (const metre of want) {
          await seek(k, metre);
          await tab.settle(2);
          const got = await scene(k);
          const perMetre = (got.size[1] * 0.62) / 250; // while following the car
          const away = Math.min(...(await marks()).filter((m) => m.side === side).map((m) => Math.hypot(m.at[0] - got.you[0], m.at[1] - got.you[1])));
          must(away <= 15 * perMetre, `${where}: with the car at ${metre} m, where ${side === "you" ? "this lap" : "the reference"} starts to brake, the nearest mark is ${(away / perMetre).toFixed(0)} m away`);
          total++;
        }
      }
    }
    return `${total} marks on ${cases.length} replays, ${nulls} zones without a braking point${nulls ? "" : ", so 'none for null' was not seen"}`;
  });

  await k.check("R7.4", "follow the car, previous and next zone, repeat one zone", async () => {
    await k.go(hash);
    const zones = lap.zones.length ? (await api.once(`sessions/${u}/zones`)).zones : [];
    const at = async (metre) => (await seek(k, metre), await k.tab.settle(30), (await scene(k)).you);
    const [a, b] = [await at(600), await at(2000)];
    near(a[0], b[0], 1, "following the car, its place in the picture (x)");
    near(a[1], b[1], 1, "following the car, its place in the picture (y)");
    await k.press("main button", "Follow the car");
    const [c, d] = [await at(600), await at(2000)];
    must(Math.hypot(c[0] - d[0], c[1] - d[1]) > 50, "not following, the car stays at the same place of the picture");
    await k.press("main button", "Follow the car");

    await seek(k, zones[0].start_m + 100);
    await k.press("main button", "Next zone");
    near(await slider(k), zones[1].start_m, 2, "after Next zone");
    await k.press("main button", "Next zone");
    near(await slider(k), zones[2].start_m, 2, "after Next zone twice");
    await k.press("main button", "Previous zone");
    near(await slider(k), zones[1].start_m, 2, "after Previous zone");

    const shortest = [...zones].sort((x, y) => mine.ms(x.end_m) - mine.ms(x.start_m) - (mine.ms(y.end_m) - mine.ms(y.start_m)))[0];
    await seek(k, shortest.start_m + 20);
    await k.press("main button", "Repeat this zone");
    await k.press("main button", "2×");
    const once = (mine.ms(shortest.end_m) - mine.ms(shortest.start_m)) / 2;
    await play(k);
    const seen = [];
    for (const end = Date.now() + once + 1500; Date.now() < end; await new Promise((ok) => setTimeout(ok, 100))) seen.push(await slider(k));
    await pause(k);
    const outside = seen.filter((m) => m < shortest.start_m - 2 || m > shortest.end_m + 2);
    must(!outside.length, `repeating zone ${shortest.number} (${shortest.start_m} to ${shortest.end_m} m), the car went to ${outside[0]} m`);
    must(seen.some((m, i) => i && m < seen[i - 1] - 50), `repeating zone ${shortest.number} never started over in ${((once + 1500) / 1000).toFixed(1)} s`);

    await k.go(`${hash}&from=1500&to=2400`);
    same(await k.tab.run(() => {
      const s = document.querySelector("input[data-part=slider]");
      return [Number(s.min), Number(s.max)];
    }), [1500, 2400], "the metres of a selected part");
  });
}
