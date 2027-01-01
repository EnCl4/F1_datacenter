/**
 * The notes of deleted drives on the Month page (feature 009, design 5.5): the button on its
 * day, the box below the calendar and the window that asks before one is removed.
 */
import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { asApiError, forgetAnswers, removeNote, type ApiError, type DeletedDrive } from "../../api";
import * as format from "../../format";
import { BUSY } from "../../parts/DeleteDrive";

/** What a button of the calendar opens, below it (R7.7, and R9.3 of feature 008). */
export function DayBox({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const box = useRef<HTMLElement>(null);
  // It is below the calendar: bring it, and the keyboard, to it.
  useEffect(() => {
    box.current?.scrollIntoView({ block: "nearest" });
    box.current?.querySelector<HTMLElement>("td button")?.focus();
  }, []);
  const close = () => {
    document.querySelector<HTMLElement>(".cal button[aria-expanded='true']")?.focus();
    onClose();
  };
  return (
    <section
      ref={box}
      className="rule"
      onKeyDown={(event) => event.key === "Escape" && close()}
    >
      <div className="head">
        <h2>{title}</h2>
        <button type="button" className="s" onClick={close}>
          Close
        </button>
      </div>
      {children}
    </section>
  );
}

/** The deleted drives of one day at one circuit. A dashed border and a word, not a colour. */
export function NoteButton({
  notes,
  thumb,
  open,
  onClick,
}: {
  notes: readonly DeletedDrive[];
  thumb: ReactNode;
  open: boolean;
  onClick: () => void;
}) {
  const laps = format.plural(
    notes.reduce((sum, n) => sum + n.full_laps, 0),
    "lap",
  );
  return (
    <button type="button" className="dayb daynote" aria-expanded={open} onClick={onClick}>
      {thumb}
      <span>
        {notes[0].track_name}
        <span className="m">{format.gameName(notes[0].game)}</span>
        <span className="m">
          {laps}
          {notes.length > 1 ? `, ${notes.length} drives` : ""}, deleted
        </span>
      </span>
    </button>
  );
}

/** What the notes hold, each with its way out of the month. */
export function NoteBox({
  notes,
  onClose,
  onRemoved,
}: {
  notes: readonly DeletedDrive[];
  onClose: () => void;
  onRemoved: (note: DeletedDrive) => void;
}) {
  const [asked, setAsked] = useState<DeletedDrive | null>(null);
  const [first] = notes;
  const what = notes.length === 1 ? "deleted drive" : `${notes.length} deleted drives`;
  return (
    <>
      <DayBox
        title={`${first.track_name}, ${format.gameName(first.game)}, ${format.dayMonth(first.started_at)}: ${what}`}
        onClose={onClose}
      >
        <p className="m s">The recording and the laps are gone. Only this note is left.</p>
        <table className="tight">
          <thead>
            <tr>
              <th>Start</th>
              <th>Type</th>
              <th className="n">Driving</th>
              <th className="n">Full laps</th>
              <th>
                <span className="unseen">Remove</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {notes.map((n) => (
              <tr key={n.session_uid}>
                <td>{format.clock(n.started_at)}</td>
                <td>{format.sessionType(n.session_type_name)}</td>
                <td className="n">{format.minutes(n.duration_s)}</td>
                <td className="n">{format.number(n.full_laps)}</td>
                <td className="n">
                  <button
                    type="button"
                    className="s"
                    data-remove={n.session_uid}
                    aria-label={`Remove from the month: ${n.track_name}, ${format.dayShort(
                      n.started_at,
                    )} ${format.clock(n.started_at)}`}
                    onClick={() => setAsked(n)}
                  >
                    Remove from the month
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </DayBox>
      {/* Beside the box, so that Escape in the window doesn't close the box too. */}
      {asked ? (
        <RemoveNote note={asked} onRemoved={onRemoved} onClose={() => setAsked(null)} />
      ) : null}
    </>
  );
}

function RemoveNote({
  note,
  onRemoved,
  onClose,
}: {
  note: DeletedDrive;
  onRemoved: (note: DeletedDrive) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const keep = useRef<HTMLButtonElement>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<ApiError | null>(null);

  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
    // Enter alone keeps it: a note can't be brought back.
    keep.current?.focus();
  }, []);

  // Closing the element gives the focus back to what had it, and then calls onClose.
  const close = () => dialog.current?.close();

  const remove = async () => {
    if (busy) return;
    setBusy(true);
    setFailure(null);
    try {
      await removeNote(note.session_uid);
    } catch (error) {
      const failed = asApiError(error);
      // Already gone: that is what was asked for.
      if (failed.code !== "note_not_found") {
        setFailure(failed);
        setBusy(false);
        return;
      }
    }
    close();
    onRemoved(note);
    forgetAnswers();
  };

  // While the request runs, Escape must not close the window.
  const hold = (event: KeyboardEvent) => {
    if (busy && event.key === "Escape") event.preventDefault();
  };

  return (
    <dialog
      ref={dialog}
      aria-labelledby="remove-title"
      onClose={onClose}
      onCancel={(event) => busy && event.preventDefault()}
      onKeyDown={hold}
    >
      <h2 id="remove-title">Remove this note?</h2>
      <p>
        {format.gameName(note.game)}, {note.track_name},{" "}
        {format.sessionType(note.session_type_name).toLowerCase()},{" "}
        {format.dayLong(note.started_at)} at {format.clock(note.started_at)},{" "}
        {format.plural(note.full_laps, "lap")}.
      </p>
      <p>It can't be brought back.</p>
      {failure ? (
        <div className="error" role="alert">
          {failure.code === "busy" ? BUSY : failure.message}
        </div>
      ) : null}
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button ref={keep} type="button" onClick={close} disabled={busy}>
          Keep it
        </button>
        <button type="button" className="del" onClick={remove} disabled={busy}>
          {busy ? "Removing…" : "Remove"}
        </button>
      </div>
    </dialog>
  );
}
