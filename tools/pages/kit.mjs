// One tab with what the `use` checks need: going to a page, reading it, and a check that
// also fails on an error in the console and starts the next one from a fresh page.
import { dayLong, clock, fail, gameName, sessionType } from "./util.mjs";

/**
 * Edge writes a refused request to the console. Only the server's `not_a_race` is expected,
 * and whatever the check itself asks for with `allow`.
 */
export async function unexpected(errors, api, allow = () => false) {
  const kept = [];
  for (const error of errors) {
    const race = /\/api\/sessions\/(\d+)\/race$/.exec(error.url ?? "");
    if (race && error.status === 409) {
      const code = await api.once(`sessions/${race[1]}/race`).then(() => null, (e) => e.code);
      if (code === "not_a_race") continue;
    }
    if (!allow(error)) kept.push(error.text.replace(/https?:\/\/(127\.0\.0\.1|localhost):\d+/, ""));
  }
  return kept;
}

export const squeeze = (text) => (text ?? "").replace(/\s+/g, " ").trim();

export async function kit(context, settings = {}) {
  const tab = await context.edge.tab({ width: 1500, ...settings });
  if (context.readOnly) await context.readOnly(tab);
  await tab.open(context.url);
  const k = {
    ...context,
    tab,
    /** A page as a fresh visit: whatever was open before is left first. */
    async go(hash) {
      await tab.hash("#/month/1999-01");
      await tab.hash(hash);
    },
    check(requirement, what, fn, { allow } = {}) {
      return context.report.check(requirement, what, async () => {
        try {
          tab.take();
          const note = await fn();
          const bad = await unexpected(tab.take().errors, context.api, allow);
          if (bad.length) fail(`console: ${bad[0]}`);
          return note;
        } catch (error) {
          await tab.send("Page.navigate", { url: "about:blank" }).catch(() => {});
          await tab.open(context.url).catch(() => {});
          throw error;
        }
      });
    },
    /** The visible text of every element that matches, on one line each. */
    texts(selector) {
      return tab.run(
        (s) => window.$$(s).map((e) => (e.innerText ?? e.textContent).replace(/\s+/g, " ").trim()),
        selector,
      );
    },
    async text(selector) {
      return (await k.texts(selector))[0] ?? null;
    },
    count(selector) {
      return tab.run((s) => window.$$(s).length, selector);
    },
    address() {
      return tab.run(() => location.hash);
    },
    /** Wait until the address matches, and then for the page. */
    async addressBecomes(pattern) {
      await tab.until((p) => new RegExp(p).test(location.hash), [pattern.source], `the address ${pattern}`);
      await tab.settle(2);
      await tab.ready();
    },
    /** A real click on the first element of `selector` whose text starts with `text`. */
    async press(selector, text = "") {
      await tab.click(
        (s, t) => window.$$(s).find((e) => (e.innerText ?? e.textContent).replace(/\s+/g, " ").trim().startsWith(t)),
        selector,
        text,
      );
      await tab.settle(2);
      await tab.ready();
    },
    /** Give an element the focus, for what is then done with the keyboard. */
    async focus(selector, text = "") {
      await tab.until(
        (s, t) => window.$$(s).some((e) => (e.innerText ?? e.textContent).replace(/\s+/g, " ").trim().startsWith(t)),
        [selector, text],
        `an element ${selector} "${text}"`,
      );
      await tab.run((s, t) => {
        const e = window.$$(s).find((x) => (x.innerText ?? x.textContent).replace(/\s+/g, " ").trim().startsWith(t));
        e.scrollIntoView({ block: "center" });
        e.focus();
      }, selector, text);
    },
    async keys(key, times = 1, options) {
      for (let i = 0; i < times; i++) await tab.key(key, options);
      await tab.settle(2);
    },
    /** The chosen drive as the top of its pages shows it. */
    picked() {
      return k.texts(".pick .sesb > span:not(.m)");
    },
  };
  return k;
}

/** How `picked()` has to read for a drive. */
export const pickedFor = (d) => [
  d.track_name,
  `${gameName(d.game)}, ${sessionType(d.session_type_name)}, ${dayLong(d.started_at)} at ${clock(d.started_at)}, ${d.car_type_name}`,
];
