/**
 * The window that deletes a drive AND its original recording (R12).
 *
 * The button stays disabled until the circuit name is typed. The server checks the name
 * again; nothing here is trusted. Refusals are shown in the server's words.
 */
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { asApiError, deleteDrive, forgetAnswers, type ApiError, type Drive } from "../api";
import * as format from "../format";

/** For the code `busy` (design 5.2). */
export const BUSY = "New recordings are being processed. Try again when they are done.";

/** Case and spaces at the ends don't count: the server's rule. */
function matchesCircuit(typed: string, circuit: string): boolean {
  const name = typed.trim().toLowerCase();
  return name !== "" && name === circuit.trim().toLowerCase();
}

export function DeleteDrive({
  drive,
  onGone,
  onClose,
}: {
  drive: Drive;
  /** The drive left the library. `complete` is false when something could not be removed. */
  onGone: (drive: Drive, complete: boolean) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<ApiError | null>(null);

  const matches = matchesCircuit(typed, drive.track_name);
  const gone = failure?.code === "partial_delete" || failure?.code === "session_not_found";

  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
    input.current?.focus();
  }, []);

  // Closing the element gives the focus back to what had it, and then calls onClose.
  const close = () => dialog.current?.close();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!matches || busy || gone) return;
    setBusy(true);
    setFailure(null);
    try {
      await deleteDrive(drive.session_uid, typed.trim());
      // First leave the drive, then read again: nothing asks for it any more.
      onGone(drive, true);
      forgetAnswers();
      close();
    } catch (error) {
      const failed = asApiError(error);
      if (failed.code === "partial_delete" || failed.code === "session_not_found") {
        onGone(drive, false);
        forgetAnswers();
      }
      setFailure(failed);
      setBusy(false);
    }
  };

  // While the request runs, Escape must not close the window.
  const hold = (event: KeyboardEvent) => {
    if (busy && event.key === "Escape") event.preventDefault();
  };

  const best = drive.best_lap_ms ? `, best lap ${format.lapTime(drive.best_lap_ms)}` : "";

  return (
    <dialog
      ref={dialog}
      aria-labelledby="delete-title"
      onClose={onClose}
      onCancel={(event) => busy && event.preventDefault()}
      onKeyDown={hold}
    >
      <form onSubmit={submit}>
        <h2 id="delete-title">Delete this drive?</h2>
        <p>
          {format.gameName(drive.game)}, {drive.track_name},{" "}
          {format.sessionType(drive.session_type_name).toLowerCase()},{" "}
          {drive.car_type_name ? `${drive.car_type_name}, ` : ""}
          {format.dayLong(drive.started_at)} at {format.clock(drive.started_at)},{" "}
          {format.plural(drive.num_full_laps, "lap")}
          {best}.
        </p>
        <p>
          The drive and its original recording are removed for good.
          {drive.num_full_laps > 0
            ? " Only a note stays in the Month page: circuit, type, time and number of laps."
            : ""}
        </p>
        {drive.starred ? (
          <p className="notice">
            This drive is marked as <strong>kept</strong>. That protects it from automatic clean-up,
            not from deleting: it will be deleted too.
          </p>
        ) : null}
        <label htmlFor="delete-name">Type {drive.track_name} to confirm</label>
        <input
          ref={input}
          id="delete-name"
          type="text"
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          // Not `disabled`: the focus, and with it the Escape key, would leave the window.
          readOnly={busy || gone}
          autoComplete="off"
          spellCheck={false}
        />
        {failure ? (
          <div className="error" role="alert">
            <div>{failure.code === "busy" ? BUSY : failure.message}</div>
            {failure.code === "partial_delete" || failure.leftBehind.length > 0 ? (
              <>
                {failure.removed.length > 0 ? (
                  <>
                    <div>Removed</div>
                    <ul>
                      {failure.removed.map((path) => (
                        <li key={path}>{path}</li>
                      ))}
                    </ul>
                  </>
                ) : null}
                <div>Left behind</div>
                {failure.leftBehind.length > 0 ? (
                  <ul>
                    {failure.leftBehind.map((path) => (
                      <li key={path}>{path}</li>
                    ))}
                  </ul>
                ) : (
                  <div className="m">The server did not list the leftover files.</div>
                )}
              </>
            ) : null}
          </div>
        ) : null}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="button" onClick={close} disabled={busy}>
            {gone ? "Close" : "Keep it"}
          </button>
          <button type="submit" className="del" disabled={!matches || busy || gone}>
            {busy ? "Deleting…" : "Delete this drive"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
