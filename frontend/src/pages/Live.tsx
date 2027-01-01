/**
 * The live page (feature 010): the drive as it happens, in two views. It isn't about a drive
 * of the library, so it needs none. It never looks live when it isn't.
 */
import { useEffect, useState } from "react";
import { LiveStore, type Status } from "../live/stream";
import type { StateMessage } from "../live/types";
import { AcLive } from "./live/ac/AcLive";
import { Store, useLive } from "./live/common";
import { Driving } from "./live/Driving";
import { Everything } from "./live/Everything";
import { problemWords } from "./live/words";

export type LiveView = "all" | "drive";

/** What fills the page when there is no drive to show. */
function waitingFor(status: Status, state: StateMessage | null): { title: string; text: string } {
  if (status === "connecting") return { title: "Connecting", text: "Asking the library for the drive." };
  if (status === "lost") {
    return { title: "The library isn't running", text: "Open it from the desktop. The page tries again every 2 s." };
  }
  const problem = problemWords(state, status);
  if (problem) return problem;
  if (status === "no_recorder") return { title: "The recorder is closed", text: "Open it to see live data." };
  return { title: "Waiting for a drive", text: "The recorder is open. The page starts by itself." };
}

function Page({ view }: { view: LiveView }) {
  const status = useLive((s) => s.status());
  const state = useLive((s) => s.data.state);
  // A drive is of one of the two games, and each has a page of its own (feature 013, D11).
  const assetto = useLive((s) => s.ac.drive !== null);
  const drive = useLive((s) => s.data.drive !== null || s.ac.drive !== null);
  const stale = useLive((s) => s.stale());
  const full = !drive || ["connecting", "lost", "no_recorder", "waiting"].includes(status);
  if (full) {
    const words = waitingFor(status, state);
    return (
      <div className="live-over" role="status">
        <p className="r">{words.title}</p>
        <p className="m">{words.text}</p>
      </div>
    );
  }
  const old = stale ? " stale" : "";
  if (assetto) {
    return (
      <div className={`live ${view === "drive" ? "live-d" : "live-ac"}${old}`}>
        <AcLive view={view} />
      </div>
    );
  }
  return (
    <div className={`live ${view === "drive" ? "live-d" : "live-all"}${old}`}>
      {view === "drive" ? <Driving /> : <Everything />}
    </div>
  );
}

export function Live({ view }: { view: LiveView }) {
  const [store] = useState(() => new LiveStore());
  useEffect(() => {
    store.start();
    // The plan is one for every page of this browser.
    const changed = () => store.refresh();
    window.addEventListener("storage", changed);
    // A page the browser keeps for "back" would hold its connection. A browser allows six to
    // one server, so after a few of them the next page would load nothing.
    const leave = () => store.close();
    const back = (event: PageTransitionEvent) => event.persisted && store.start();
    window.addEventListener("pagehide", leave);
    window.addEventListener("pageshow", back);
    return () => {
      window.removeEventListener("storage", changed);
      window.removeEventListener("pagehide", leave);
      window.removeEventListener("pageshow", back);
      store.close();
    };
  }, [store]);
  return (
    <Store.Provider value={store}>
      <h1 className="unseen">Live</h1>
      <Page view={view} />
    </Store.Provider>
  );
}
