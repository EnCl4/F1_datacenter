// A headless Edge of our own, driven over its debugging protocol. No package needed.
import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { atEnd, killTree, sleep, tempFolder } from "./util.mjs";

const EDGE = [
  process.env.EDGE_PATH,
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
];

export async function startEdge({ headless = true, port = 0 } = {}) {
  const exe = EDGE.find((p) => p && existsSync(p));
  if (!exe) throw new Error("Edge not found: set EDGE_PATH");
  const profile = tempFolder("rdc-edge-"); // empty, and removed at the end
  const proc = spawn(exe, [
    // A window that another one covers is not slowed down, so that replay can be measured.
    ...(headless ? ["--headless=new"] : ["--disable-features=CalculateNativeWinOcclusion"]),
    `--user-data-dir=${profile}`, `--remote-debugging-port=${port}`,
    "--guest", "--disable-sync", "--disable-extensions", "--no-first-run", "--no-default-browser-check",
    "--window-size=1500,900", "about:blank",
  ], { stdio: ["ignore", "ignore", "pipe"] });
  const stop = () => killTree(proc);
  atEnd(stop);

  // Edge says where it listens: on stderr, and with port 0 also in its profile.
  let said = "";
  proc.stderr.on("data", (part) => (said = (said + part).slice(-20_000)));
  let address;
  for (let i = 0; i < 150 && !address; i++) {
    await sleep(100);
    address = /DevTools listening on (ws:\/\/\S+)/.exec(said)?.[1];
    if (address) break;
    try {
      const [at, path] = readFileSync(join(profile, "DevToolsActivePort"), "utf8").split("\n");
      if (path) address = `ws://127.0.0.1:${at.trim()}${path.trim()}`;
    } catch {}
  }
  if (!address) throw new Error("Edge did not open its debugging port");
  const socket = new WebSocket(address);
  await new Promise((ok, no) => ((socket.onopen = ok), (socket.onerror = no)));

  let id = 0;
  const waiting = new Map();
  const tabs = new Map(); // sessionId -> tab
  /** No call may wait for ever: a page that no longer answers is a failed check, not a hang. */
  const send = (method, params = {}, sessionId) =>
    new Promise((resolve, reject) => {
      const at = ++id;
      const timer = setTimeout(() => {
        waiting.delete(at);
        reject(new Error(`${method}: the browser did not answer within 60 s`));
      }, 60_000);
      waiting.set(at, { resolve, reject, method, timer });
      socket.send(JSON.stringify({ id: at, method, params, sessionId }));
    });
  socket.onmessage = (message) => {
    const data = JSON.parse(message.data);
    if (data.id) {
      const call = waiting.get(data.id);
      if (!call) return;
      waiting.delete(data.id);
      clearTimeout(call.timer);
      if (data.error) call.reject(new Error(`${call.method}: ${data.error.message}`));
      else call.resolve(data.result);
    } else tabs.get(data.sessionId)?.heard(data.method, data.params);
  };

  // As a guest, Edge makes no tab or context for the protocol (it hangs or ends). So the
  // first page stays empty and opens every tab itself, as a window of its own. All tabs
  // share the guest's storage.
  const pages = async () => (await send("Target.getTargets")).targetInfos.filter((t) => t.type === "page");
  const attach = async (targetId) => (await send("Target.attachToTarget", { targetId, flatten: true })).sessionId;
  let opener;
  for (let i = 0; i < 100 && !opener; i++) {
    const [first] = await pages();
    if (first) opener = await attach(first.targetId);
    else await sleep(100);
  }
  let opened = 0;
  let queue = Promise.resolve();
  const openTab = async (settings) => {
    const mark = `about:blank#tab${++opened}`;
    await send("Runtime.evaluate", {
      expression: `window.open("${mark}", "_blank", "noopener,width=${settings.width ?? 1500},height=900")`,
      userGesture: true,
    }, opener);
    let target;
    for (let i = 0; i < 100 && !target; i++) {
      target = (await pages()).find((t) => t.url === mark);
      if (!target) await sleep(50);
    }
    if (!target) throw new Error("Edge did not open a new tab");
    const sessionId = await attach(target.targetId);
    const tab = new Tab((method, params) => send(method, params, sessionId));
    tabs.set(sessionId, tab);
    await tab.prepare(settings);
    tab.close = async () => {
      tabs.delete(sessionId);
      await send("Target.closeTarget", { targetId: target.targetId }).catch(() => {});
    };
    return tab;
  };

  return {
    /** A tab in a window of its own, with its own emulated settings. */
    tab(settings = {}) {
      const tab = queue.then(() => openTab(settings));
      queue = tab.catch(() => {});
      return tab;
    },
    async close() {
      await Promise.race([send("Browser.close").catch(() => {}), sleep(1500)]);
      socket.close();
      await sleep(300);
      stop();
    },
  };
}

// Runs in every document before the page's own script: counts the calls on the way.
const COUNT_CALLS = `(() => {
  window.__pending = 0;
  const real = window.fetch;
  window.fetch = async (...args) => {
    window.__pending++;
    try {
      const response = await real(...args);
      await response.clone().arrayBuffer().catch(() => {});
      return response;
    } finally {
      setTimeout(() => window.__pending--, 0);
    }
  };
  window.$$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  window.__byText = (selector, text) => window.$$(selector).find((e) => e.textContent.trim() === text);
})()`;

const KEYS = {
  Tab: 9, Enter: 13, Escape: 27, " ": 32, ArrowLeft: 37, ArrowUp: 38, ArrowRight: 39, ArrowDown: 40,
};

class Tab {
  constructor(send) {
    this.send = send;
    /** Console errors and warnings, exceptions and failed loads since the last `take()`. */
    this.errors = [];
    /** Every address asked for since the last `take()`. */
    this.requests = [];
    /** A log of the network for finding a stuck request. */
    this.network = [];
    this.calls = new Map(); // requestId -> {url, method, status}
  }

  async prepare({ scheme = "light", reducedMotion = false, width = 1500, height = 900 }) {
    for (const domain of ["Page", "Runtime", "Log", "Network"]) await this.send(`${domain}.enable`);
    await this.send("Page.addScriptToEvaluateOnNewDocument", { source: COUNT_CALLS });
    await this.send("Emulation.setFocusEmulationEnabled", { enabled: true });
    await this.emulate(scheme, reducedMotion);
    await this.size(width, height);
  }

  /** Let only GET requests leave the browser: for pages served by somebody else. */
  blockWrites() {
    this.writesBlocked = true;
    return this.send("Fetch.enable", { patterns: [{ urlPattern: "*" }] });
  }

  heard(method, p) {
    if (method === "Fetch.requestPaused") {
      const read = ["GET", "HEAD", "OPTIONS"].includes(p.request.method);
      const answer = read ? ["Fetch.continueRequest", {}] : ["Fetch.failRequest", { errorReason: "BlockedByClient" }];
      this.send(answer[0], { requestId: p.requestId, ...answer[1] }).catch(() => {});
      return;
    }
    const note = (what) => {
      this.network.push({ at: Date.now(), event: method, ...what });
      if (this.network.length > 600) this.network.shift();
    };
    if (method === "Runtime.exceptionThrown") {
      const text = p.exceptionDetails.exception?.description ?? p.exceptionDetails.text;
      this.errors.push({ text: `exception: ${text.split("\n")[0]}` });
    } else if (method === "Runtime.consoleAPICalled" && ["error", "warning", "assert"].includes(p.type)) {
      const text = p.args.map((a) => a.value ?? a.description ?? "").join(" ");
      this.errors.push({ text: `console ${p.type}: ${text.slice(0, 200)}` });
    } else if (method === "Log.entryAdded" && ["error", "warning"].includes(p.entry.level)) {
      const call = this.calls.get(p.entry.networkRequestId);
      this.errors.push({
        text: `${p.entry.level}: ${p.entry.text.slice(0, 200)}${p.entry.url ? ` ${p.entry.url}` : ""}`,
        url: call?.url ?? p.entry.url, method: call?.method, status: call?.status,
      });
    } else if (method === "Network.requestWillBeSent") {
      this.requests.push(p.request.url);
      this.calls.set(p.requestId, { url: p.request.url, method: p.request.method });
      note({ id: p.requestId, method: p.request.method, url: p.request.url });
    } else if (method === "Network.webSocketCreated") {
      this.requests.push(p.url);
    } else if (method === "Network.responseReceived") {
      const call = this.calls.get(p.requestId);
      if (call) call.status = p.response.status;
      note({ id: p.requestId, status: p.response.status, connection: p.response.connectionId, timing: p.response.timing });
    } else if (method === "Network.loadingFinished" || method === "Network.loadingFailed") {
      note({ id: p.requestId, error: p.errorText });
    }
  }

  take() {
    const taken = { errors: this.errors, requests: this.requests };
    this.errors = [];
    this.requests = [];
    return taken;
  }

  /** Run a function in the page and give back what it returns. */
  async run(fn, ...args) {
    const result = await this.send("Runtime.evaluate", {
      expression: `(${fn})(...${JSON.stringify(args)})`,
      returnByValue: true, awaitPromise: true, userGesture: true,
    });
    if (result.exceptionDetails) {
      const detail = result.exceptionDetails;
      throw new Error(`in the page: ${detail.exception?.description ?? detail.text}`);
    }
    return result.result.value;
  }

  async until(fn, args = [], what = String(fn), ms = 8000) {
    const end = Date.now() + ms;
    for (;;) {
      if (await this.run(fn, ...args).catch(() => false)) return;
      if (Date.now() > end) throw new Error(`waited in vain for ${what.slice(0, 160)}`);
      await sleep(25);
    }
  }

  /** No call on the way and nothing "Loading", for a few pictures in a row. */
  ready(ms = 15000) {
    return this.run((limit) => new Promise((ok, no) => {
      const end = Date.now() + limit;
      let quiet = 0;
      const look = () => {
        const main = document.querySelector("main");
        quiet = main && !window.__pending && !main.textContent.includes("Loading") ? quiet + 1 : 0;
        if (quiet >= 3) return ok(true);
        if (Date.now() > end) return no(new Error(`the page was not ready after ${limit} ms: ${location.hash}`));
        requestAnimationFrame(look);
      };
      look();
    }), ms);
  }

  /** Wait until drawings have followed a change. */
  settle(frames = 3) {
    return this.run((n) => new Promise((ok) => {
      const next = (left) => (left ? requestAnimationFrame(() => next(left - 1)) : ok(true));
      next(n);
    }), frames);
  }

  async open(url) {
    await this.send("Page.navigate", { url: "about:blank" });
    await this.send("Page.navigate", { url });
    await this.until(() => !!document.querySelector("main"), [], `the page at ${url}`, 20000);
    await this.ready();
  }

  async reload() {
    await this.send("Page.reload");
    await sleep(120);
    await this.until(() => !!document.querySelector("main"), [], "the page after a reload");
    await this.ready();
  }

  async hash(value) {
    await this.run((h) => { location.hash = h; }, value);
    await this.settle(2);
    await this.ready();
  }

  size(width, height = 900) {
    this.width = width;
    return this.send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
  }

  emulate(scheme, reducedMotion = false) {
    return this.send("Emulation.setEmulatedMedia", {
      features: [
        { name: "prefers-color-scheme", value: scheme },
        { name: "prefers-reduced-motion", value: reducedMotion ? "reduce" : "no-preference" },
      ],
    });
  }

  mouse(type, x, y, extra = {}) {
    const button = type === "mouseMoved" && !extra.buttons ? "none" : "left";
    return this.send("Input.dispatchMouseEvent", { type, x, y, button, clickCount: 1, ...extra });
  }

  /** The place of the element `find` returns, scrolled into view. */
  async place(find, args = []) {
    await this.until(
      `(...a) => !!(${find})(...a)`, args, `an element: ${String(find)} ${JSON.stringify(args)}`,
    );
    // Rows of the drive list get their real height once they are in view (content-visibility),
    // which moves them a frame after the jump: scroll again until the place stays the same.
    const scroll = () => this.run(`(...a) => {
      const e = (${find})(...a);
      e.scrollIntoView({ block: "center", inline: "nearest" });
      return Math.round(e.getBoundingClientRect().top);
    }`, ...args);
    for (let i = 0, before = null, top = await scroll(); i < 10 && top !== before; i += 1) {
      await this.settle(2);
      before = top;
      top = await scroll();
    }
    return this.run(`(...a) => {
      const e = (${find})(...a);
      const r = e.getBoundingClientRect();
      const x = r.x + r.width / 2, y = r.y + r.height / 2;
      const hit = document.elementFromPoint(x, y);
      return { x, y, box: [r.x, r.y, r.width, r.height], ok: e === hit || e.contains(hit), hit: hit?.outerHTML.slice(0, 120) };
    }`, ...args);
  }

  /** A real click in the middle of the element `find(...args)` returns. */
  async click(find, ...args) {
    const at = await this.place(find, args);
    if (!at.ok) throw new Error(`a click on ${String(find)} ${JSON.stringify(args)} would hit ${at.hit}`);
    await this.mouse("mouseMoved", at.x, at.y);
    await this.mouse("mousePressed", at.x, at.y);
    await this.mouse("mouseReleased", at.x, at.y);
    await this.settle(1);
  }

  async key(key, { shift = false } = {}) {
    const text = key === "Enter" ? "\r" : key === " " ? " " : undefined;
    const code = key === " " ? "Space" : key;
    const base = { key, code, windowsVirtualKeyCode: KEYS[key], modifiers: shift ? 8 : 0 };
    await this.send("Input.dispatchKeyEvent", { type: text ? "keyDown" : "rawKeyDown", text, ...base });
    await this.send("Input.dispatchKeyEvent", { type: "keyUp", ...base });
  }

  type(text) {
    return this.send("Input.insertText", { text });
  }

  /** Set a field so that React notices. */
  async set(find, value, ...args) {
    await this.run(`(value, ...a) => {
      const e = (${find})(...a);
      const proto = e instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(e, value);
      e.dispatchEvent(new Event("input", { bubbles: true }));
      e.dispatchEvent(new Event("change", { bubbles: true }));
    }`, value, ...args);
    await this.settle(2);
  }

  async screenshot({ full = false } = {}) {
    let clip;
    if (full) {
      const { cssContentSize: s } = await this.send("Page.getLayoutMetrics");
      clip = { x: 0, y: 0, width: this.width, height: Math.ceil(s.height), scale: 1 };
    }
    const shot = await this.send("Page.captureScreenshot", { format: "png", captureBeyondViewport: full, clip });
    return Buffer.from(shot.data, "base64");
  }
}
