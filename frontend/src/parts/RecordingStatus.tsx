import type { RecorderState } from "../api";

/**
 * Says plainly when nothing is being recorded: the recorder is started by hand, and a
 * drive made before that can't be recovered. On every page, at the top right.
 */
export function RecordingStatus({ status }: { status: RecorderState | null }) {
  if (!status) return null;

  // The recorder window is closing: nothing is processed until it has its answer.
  if (status.state === "choosing") {
    return (
      <div className="rec">
        <span className="dot" aria-hidden="true" />
        <span>
          <strong>Waiting for your choice in the recorder window.</strong>
        </span>
      </div>
    );
  }

  if (!status.recording) {
    return (
      <div className="rec idle">
        <span className="dot" aria-hidden="true" />
        <span>
          <strong>Not recording.</strong> Sessions you drive right now are not being captured.{" "}
          <span className="m">Open Racing Data Center from your desktop to start.</span>
        </span>
      </div>
    );
  }

  const late = status.session?.started_late;
  return (
    <div className="rec live">
      <span className="dot" aria-hidden="true" />
      <span>
        <strong>Recording</strong>
        {status.session ? ` — lap ${status.session.current_lap || 1}` : ""}
        {late ? " · started mid-session, earlier laps were not captured" : ""}
        {status.message ? <span className="m"> {status.message}</span> : null}
      </span>
    </div>
  );
}
