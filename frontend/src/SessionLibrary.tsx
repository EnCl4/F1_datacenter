import { useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  formatDate,
  formatDuration,
  formatLapTime,
  type Processing,
  type SessionRow,
  type TrackRow,
} from "./api";
import { DeleteSessionDialog } from "./DeleteSessionDialog";

const CATEGORIES = [
  ["", "All types"],
  ["race", "Race"],
  ["qualifying", "Qualifying"],
  ["practice", "Practice"],
  ["time_trial", "Time trial"],
] as const;

/**
 * FR-022 and constitution principle VI: never show a lap time without the context needed
 * to judge whether it is comparable. That is why every card carries the assists, weather
 * and difficulty alongside the best lap, rather than the time alone.
 */
function SessionCard({
  session,
  onOpen,
  onDelete,
}: {
  session: SessionRow;
  onOpen: () => void;
  onDelete: () => void;
}) {
  return (
    <div className="card-row">
      <button className="card" onClick={onOpen}>
      <div className="title">
        {session.track_name}
        <span className={`tag ${session.session_category === "race" ? "race" : ""}`}>
          {session.session_type_name}
        </span>
        {session.started_late ? <span className="tag warn">started late</span> : null}
        {!session.ended_naturally ? <span className="tag warn">{session.end_reason}</span> : null}
        {session.loss_pct > 1 ? (
          <span className="tag bad">{session.loss_pct.toFixed(1)}% lost</span>
        ) : null}
        {session.starred ? <span className="tag">kept</span> : null}
      </div>

      <div className="best">
        <div className="time">{formatLapTime(session.best_lap_ms)}</div>
        <div className="label">
          {session.best_lap_ms ? `best · lap ${session.best_lap_number}` : "no counting lap"}
        </div>
      </div>

      <div className="meta">
        {formatDate(session.started_at)} · {formatDuration(session.duration_s)} ·{" "}
        {session.num_laps} lap{session.num_laps === 1 ? "" : "s"} ({session.num_counting_laps}{" "}
        counting)
      </div>

      <div className="ctx">
        {session.weather_name} · track {session.track_temp_c}°C · air {session.air_temp_c}°C · AI{" "}
        {session.ai_difficulty} · {session.assists_summary}
      </div>
      </button>
      <button
        type="button"
        className="card-delete"
        title="Delete this session permanently"
        aria-label={`Delete session: ${session.track_name}, ${session.session_type_name}, ${formatDate(session.started_at)}`}
        onClick={(e) => {
          e.stopPropagation();
          onDelete();
        }}
      >
        Delete
      </button>
    </div>
  );
}

/** What the library is doing with new recordings, and which ones it couldn't process. */
function ProcessingLines({ processing }: { processing: Processing | undefined }) {
  if (!processing) return null;
  const { running, done, total, problems } = processing;
  return (
    <>
      {running && total > 0 ? (
        <div className="notice-progress" role="status">
          Processing new recordings: {done} of {total} done. They appear here when ready.
        </div>
      ) : null}
      {problems.map((p) => (
        <div key={`${p.name}: ${p.message}`} className="notice-warn problem">
          Couldn't process {p.name}: {p.message}. The recording is kept.
        </div>
      ))}
    </>
  );
}

export function SessionLibrary({
  onOpen,
  onTotal,
  processing,
  revision,
}: {
  onOpen: (uid: string) => void;
  onTotal: (total: number) => void;
  processing: Processing | undefined;
  /** The library's revision; null until the first status answer, and nothing loads before it. */
  revision: number | null;
}) {
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [tracks, setTracks] = useState<TrackRow[]>([]);
  const [track, setTrack] = useState("");
  const [category, setCategory] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [pendingDelete, setPendingDelete] = useState<SessionRow | null>(null);
  // Bumped after a deletion so the list (and the circuit filter counts) reload.
  const [reload, setReload] = useState(0);

  const params = useMemo(() => {
    const p: Record<string, string> = { limit: "200" };
    if (track) p.track_id = track;
    if (category) p.session_category = category;
    if (from) p.from = from;
    if (to) p.to = to;
    return p;
  }, [track, category, from, to]);

  // Each effect below ignores the answer of a request that a newer one has replaced.
  useEffect(() => {
    if (revision === null) return;
    let replaced = false;
    api
      .tracks()
      .then((r) => !replaced && setTracks(r.items))
      .catch(() => {}); // Keep the circuits already listed.
    return () => {
      replaced = true;
    };
  }, [reload, revision]);

  // The request whose answer is on screen.
  const shown = useRef<{ params: Record<string, string>; reload: number } | null>(null);

  useEffect(() => {
    if (revision === null) return;
    let replaced = false;
    // Only the revision changed: reload without "loading", and keep the list if it fails.
    const quiet = shown.current?.params === params && shown.current.reload === reload;
    if (!quiet) setLoading(true);
    api
      .sessions(params)
      .then((r) => {
        if (replaced) return;
        shown.current = { params, reload };
        setSessions(r.items);
        onTotal(r.total);
        setError(null);
        setLoading(false);
      })
      .catch((e: Error) => {
        if (replaced || quiet) return;
        setError(e.message);
        setLoading(false);
      });
    return () => {
      replaced = true;
    };
  }, [params, onTotal, reload, revision]);

  const filtered = track || category || from || to;

  return (
    <>
      <div className="filters">
        <select value={track} onChange={(e) => setTrack(e.target.value)}>
          <option value="">All circuits</option>
          {tracks.map((t) => (
            <option key={t.track_id} value={String(t.track_id)}>
              {t.track_name} ({t.session_count})
            </option>
          ))}
        </select>

        <select value={category} onChange={(e) => setCategory(e.target.value)}>
          {CATEGORIES.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>

        <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} title="From" />
        <input type="date" value={to} onChange={(e) => setTo(e.target.value)} title="To" />

        {filtered ? (
          <button
            className="clear"
            onClick={() => {
              setTrack("");
              setCategory("");
              setFrom("");
              setTo("");
            }}
          >
            Clear filters
          </button>
        ) : null}
      </div>

      <ProcessingLines processing={processing} />

      {error ? <div className="error">{error}</div> : null}

      {!error && !loading && sessions.length === 0 && (filtered || !processing?.running) ? (
        <div className="empty">
          {filtered
            ? "No sessions match these filters."
            : "No sessions recorded yet. Start the recorder, then drive."}
        </div>
      ) : null}

      <div className="sessions">
        {sessions.map((s) => (
          <SessionCard
            key={s.session_uid}
            session={s}
            onOpen={() => onOpen(s.session_uid)}
            onDelete={() => setPendingDelete(s)}
          />
        ))}
      </div>

      {pendingDelete ? (
        <DeleteSessionDialog
          session={pendingDelete}
          onClose={(changed) => {
            setPendingDelete(null);
            // A partial deletion has already tombstoned the session: refresh the list.
            if (changed) setReload((n) => n + 1);
          }}
          onDeleted={() => {
            setPendingDelete(null);
            setReload((n) => n + 1);
          }}
        />
      ) : null}
    </>
  );
}
