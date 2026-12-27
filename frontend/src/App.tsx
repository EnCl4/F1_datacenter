import { useEffect, useState } from "react";
import { api, type RecorderState } from "./api";
import { SessionLibrary } from "./SessionLibrary";
import { SessionDetail } from "./SessionDetail";
import { Compare } from "./Compare";

/**
 * FR-029: the library must say plainly when nothing is being recorded.
 *
 * The project owner chose manual start, accepting that a session driven before the
 * recorder is running cannot be recovered. This banner is the safety net for that
 * decision -- it is not decoration.
 */
function RecordingBanner({ status }: { status: RecorderState | null }) {
  if (!status) return null;

  if (!status.recording) {
    return (
      <div className="banner idle">
        <span className="dot" />
        <span>
          <strong>Not recording.</strong> Sessions you drive right now are not being captured.
        </span>
        <span className="hint">Open F1 Data Center from your desktop to start.</span>
      </div>
    );
  }

  const late = status.session?.started_late;
  return (
    <div className="banner live">
      <span className="dot" />
      <span>
        <strong>Recording</strong>
        {status.session ? ` — lap ${status.session.current_lap || 1}` : ""}
        {late ? " · started mid-session, earlier laps were not captured" : ""}
      </span>
      {status.message ? <span className="hint">{status.message}</span> : null}
    </div>
  );
}

export function App() {
  const [selected, setSelected] = useState<string | null>(null);
  // library -> detail -> compare; "comparing" is only meaningful while a session is selected.
  const [comparing, setComparing] = useState(false);
  const [status, setStatus] = useState<RecorderState | null>(null);
  const [total, setTotal] = useState<number | null>(null);
  // Null until the first status answer (or failure). The library waits for it before
  // loading, so a session finished after that load always shows up as a new revision.
  const [revision, setRevision] = useState<number | null>(null);
  const pollEvery = status?.processing?.running ? 2000 : 5000;

  useEffect(() => {
    let cancelled = false;
    let sent = 0;
    let answered = 0;
    const poll = () => {
      const n = ++sent;
      // An answer that arrives after a newer one is dropped.
      const late = () => {
        if (cancelled || n < answered) return true;
        answered = n;
        return false;
      };
      api
        .status()
        .then((s) => {
          if (late()) return;
          setStatus(s);
          setRevision((r) => s.processing?.library_revision ?? r ?? 0);
        })
        .catch(() => {
          if (late()) return;
          setStatus(null);
          setRevision((r) => r ?? 0);
        });
    };
    poll();
    const timer = setInterval(poll, pollEvery);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [pollEvery]);

  return (
    <div className="app">
      <header className="top">
        <h1>F1 Data Center</h1>
        {total !== null ? (
          <span className="count">
            {total} session{total === 1 ? "" : "s"}
          </span>
        ) : null}
      </header>

      <RecordingBanner status={status} />

      {selected && comparing ? (
        <Compare sessionUid={selected} onBack={() => setComparing(false)} />
      ) : selected ? (
        <SessionDetail
          uid={selected}
          onBack={() => setSelected(null)}
          onCompare={() => setComparing(true)}
          onDeleted={() => setSelected(null)}
        />
      ) : (
        <SessionLibrary
          onOpen={setSelected}
          onTotal={setTotal}
          processing={status?.processing}
          revision={revision}
        />
      )}
    </div>
  );
}
