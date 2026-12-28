import type { Drive } from "../calls";
import { percent } from "../format";

/** What to know about a recording: started late, ended early, data lost, kept, parts. */
export function Marks({ drive, parts = 1 }: { drive: Drive; parts?: number }) {
  return (
    <>
      {drive.started_late ? <span className="tag warn">started late</span> : null}{" "}
      {!drive.ended_naturally ? <span className="tag warn">ended early</span> : null}{" "}
      {drive.loss_pct > 1 ? (
        <span className="tag warn">{percent(drive.loss_pct)} of data lost</span>
      ) : null}{" "}
      {drive.starred ? <span className="tag">kept</span> : null}{" "}
      {parts > 1 ? <span className="tag">recorded in {parts} parts</span> : null}
    </>
  );
}
