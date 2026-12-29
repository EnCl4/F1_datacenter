// Checks of the new pages (specs/008-new-pages/verification.md, section 1). Needs Node 22.
//
//   node tools/check_pages.mjs live
//   node tools/check_pages.mjs views|use|times|replay|look --data <a copy of the library>
//        [--only <text>] [--out <folder>] [--url <address of the pages>]
//        [--app <folder with src/ and frontend/dist>] [--debug-port <n>] [--headless]
//
// `live` checks the live page with made-up messages from a server of its own: no library.
// It is also the last part of `use`.
//
// It starts the library on the copy with `f1dc serve` and opens it in an Edge of its own.
// It builds nothing: run `npm run build` first. It never takes the real library, and drives
// are only deleted on a second copy that it makes and removes by itself.
//
// --data    Must be a copy: it, its raw/ and derived/ folders must really lie inside the
//           temporary folder of this user, and outside C:\F1Data.
// --url     Check pages served by something else (before the switch: a Vite server). What
//           deletes is then not run, and nothing but GET requests leaves the browser.
// --only    Only the checks (or, for views, the views) whose text holds this.
// --headless  Only to try `replay` without a window; its numbers then don't count.
import { existsSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { startEdge } from "./pages/browser.mjs";
import { checkCopy, drivesOf, pageIsNew, readText, reader, serve } from "./pages/library.mjs";
import { look, replay, times } from "./pages/speed.mjs";
import { use } from "./pages/use.mjs";
import { liveChecks } from "./pages/use_live.mjs";
import { endAll, Report } from "./pages/util.mjs";
import { views } from "./pages/views.mjs";

const COMMANDS = { views, use, times, replay, look };

function options() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: {
      data: { type: "string" }, only: { type: "string" }, out: { type: "string" }, url: { type: "string" },
      app: { type: "string" }, "debug-port": { type: "string" }, headless: { type: "boolean" },
    },
  });
  const command = positionals[0];
  if (positionals.length !== 1 || (command !== "live" && (!COMMANDS[command] || !values.data))) {
    console.error("usage: node tools/check_pages.mjs live | views|use|times|replay|look --data <a copy of the library>");
    process.exit(2);
  }
  return { command, ...values };
}

const stop = (message) => {
  console.error(message);
  process.exit(2);
};

/** The live page needs no library. */
async function live({ app, out, only }) {
  const index = join(app, "frontend", "dist", "index.html");
  if (!existsSync(index)) stop(`no built pages at ${index}: run "npm run build" in frontend/`);
  const report = new Report(only);
  let edge;
  try {
    edge = await startEdge();
    await liveChecks({ app, report, edge });
    process.exitCode = report.finish(out);
  } finally {
    await edge?.close();
    endAll();
  }
}

async function main() {
  const args = options();
  const app = resolve(args.app ?? join(dirname(fileURLToPath(import.meta.url)), ".."));
  const stamp = new Date().toISOString().slice(0, 19).replace(/:/g, "-");
  const out = resolve(args.out ?? join(tmpdir(), "rdc-check", `${args.command}-${stamp}`));
  if (args.command === "live") return live({ app, out, only: args.only });
  const data = resolve(args.data);
  const refused = checkCopy(data);
  if (refused) stop(`refused: ${refused}`);
  mkdirSync(out, { recursive: true });

  if (!args.url) {
    const index = join(app, "frontend", "dist", "index.html");
    if (!existsSync(index)) stop(`no built pages at ${index}: run "npm run build" in frontend/, or give --url`);
    if (!pageIsNew(readText(index))) stop(`${index} holds the old pages: until the switch, give --url, or --app with a build of the new ones`);
  }

  const report = new Report(args.command === "views" ? null : args.only);
  const context = { app, data, out, report, only: args.only, headless: !!args.headless };
  let edge;
  let server;
  try {
    if (args.url) {
      context.url = args.url;
      context.api = reader(args.url);
      const health = await context.api("health");
      if (/^c:[\\/]f1data([\\/]|$)/i.test(health.data_dir)) stop(`refused: ${args.url} serves the real library`);
      console.log(`pages at ${args.url}, which serves ${health.data_dir}; nothing will be deleted there`);
      context.readOnly = async (tab) => tab.blockWrites();
    } else {
      server = await serve(app, data);
      context.url = server.url;
      context.api = server.api;
    }
    context.drives = await drivesOf(context.api);
    const headless = args.command !== "replay" || !!args.headless;
    edge = await startEdge({ headless, port: Number(args["debug-port"] ?? 0) });
    context.edge = edge;
    const started = Date.now();
    await COMMANDS[args.command](context);
    console.log(`${args.command} took ${((Date.now() - started) / 1000).toFixed(0)} s`);
    process.exitCode = report.finish(out);
  } finally {
    await edge?.close();
    server?.stop();
    endAll();
  }
}

main().catch((error) => {
  console.error(error.stack ?? error);
  endAll();
  process.exit(1);
});
