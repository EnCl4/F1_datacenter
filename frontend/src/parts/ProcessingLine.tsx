import { NOT_RUNNING, type Processing } from "../calls";

/**
 * Lines under the header: the library doesn't answer, or what it is doing with new
 * recordings and which ones it couldn't process.
 */
export function ProcessingLine({
  processing,
  reachable,
}: {
  processing: Processing | undefined;
  reachable: boolean;
}) {
  return (
    <div className="lines">
      {!reachable ? (
        <div className="warn" role="alert">
          {NOT_RUNNING}
        </div>
      ) : null}
      {processing?.running && processing.total > 0 ? (
        <div role="status">
          Processing new recordings: {processing.done} of {processing.total} done. They appear here
          when ready.
        </div>
      ) : null}
      {processing?.problems.map((p) => (
        <div key={`${p.name}: ${p.message}`} className="warn">
          Couldn't process {p.name}: {p.message}. The recording is kept.
        </div>
      ))}
    </div>
  );
}
