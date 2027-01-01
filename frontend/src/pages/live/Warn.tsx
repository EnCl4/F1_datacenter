/** The warnings, and what says that the values are old (design 5.5, R1.4, R1.5, R5). */
import type { LiveStore } from "../../live/stream";
import { warningText, type Warning, type WarningIcon } from "../../live/warnings";
import { useLive } from "./common";
import { problemWords } from "./words";

const ICONS: Record<WarningIcon, string> = {
  sc: "M3 15h18l-2-6H5zM8 9l1-3h6l1 3",
  flag: "M5 22V3h13l-3 4 3 4H7",
  tyre: "M12 3a9 9 0 1 0 .01 0zM12 8a4 4 0 1 0 .01 0z",
  rain: "M12 3c4 6 6 8 6 12a6 6 0 0 1-12 0c0-4 2-6 6-12z",
  hot: "M10 14V4h4v10a4 4 0 1 1-4 0z",
  warn: "M12 3l10 18H2zM12 10v5M12 17.5v1",
  car: "M4 16h16v-4l-3-1-2-4H9l-2 4-3 1zM7 16v2M17 16v2",
};

function Icon({ kind }: { kind: WarningIcon }) {
  return (
    <span className={kind === "flag" ? "ic fl" : "ic"} aria-hidden="true">
      <svg viewBox="0 0 24 24">
        <path d={ICONS[kind]} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
      </svg>
    </span>
  );
}

/** Why the values are old, "" while they are live. */
export function staleText(store: LiveStore): string {
  if (!store.stale()) return "";
  const state = store.data.state;
  const status = store.status();
  const problem = problemWords(state, status);
  if (state?.problem === "error" && problem) return `${problem.title}: values may be old`;
  if (store.paused()) return "Paused";
  if (status === "ended") {
    return state?.problem === "recorder"
      ? "The recorder window was closed: these are the last values"
      : "The drive has ended: these are its last values";
  }
  if (state?.problem === "live_service" && problem) return `${problem.title}. ${problem.text}`;
  const why = store.stalled() ? "the library doesn't answer" : "paused, or the game stopped sending";
  return `No data for ${store.silentSeconds()} s: ${why}`;
}

/** What to know besides, when nothing else is to be said. */
function note(store: LiveStore): string {
  const state = store.data.state;
  if (state?.reading) return "Reading the drive so far";
  return state?.problem === "incomplete" ? problemWords(state, store.status())!.title : "";
}

/** While driving: only what matters most (R5.4). */
export function TopWarning() {
  const stale = useLive(staleText);
  const first = useLive((s) => s.warnings[0] as Warning | undefined);
  const quiet = useLive(note);
  const shown = stale
    ? { icon: "warn" as const, text: stale }
    : first
      ? { icon: first.icon, text: warningText(first) }
      : null;
  return (
    <div className={shown ? "dw on" : "dw"} role="status">
      {shown ? (
        <>
          <Icon kind={shown.icon} />
          <span>{shown.text}</span>
        </>
      ) : (
        <span className="l">{quiet || "No warnings"}</span>
      )}
    </div>
  );
}

/** In "Everything": up to five, the most important first. */
export function Warnings() {
  const stale = useLive(staleText);
  const warnings = useLive((s) => s.warnings);
  const quiet = useLive(note);
  const shown = warnings.slice(0, stale ? 4 : 5);
  return (
    <div className="warnrow" role="status">
      {stale ? (
        <div className="first">
          <Icon kind="warn" />
          {stale}
        </div>
      ) : null}
      {shown.map((w, i) => (
        <div key={w.id} className={i || stale ? undefined : "first"}>
          <Icon kind={w.icon} />
          {w.title}
          {w.detail ? <span className="detail">{w.detail}</span> : null}
        </div>
      ))}
      {quiet ? <div className="m">{quiet}</div> : null}
      {!stale && !shown.length && !quiet ? <div className="m">No warnings</div> : null}
    </div>
  );
}
