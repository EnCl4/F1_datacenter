import type { ReactNode } from "react";

/** The top of a page: its sentence, a quiet line under it, and its buttons at the right. */
export function Head({
  title,
  sub,
  children,
}: {
  title: ReactNode;
  sub?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="head">
      <div>
        <h1>{title}</h1>
        {sub ? <p className="m">{sub}</p> : null}
      </div>
      {children ? <div className="row">{children}</div> : null}
    </div>
  );
}

/** A big number with what it is above and a note below. Put several in a `.stats` box. */
export function Stat({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
  return (
    <div>
      <div className="m s">{label}</div>
      <div className="big r">{value}</div>
      {note ? <div className="m s">{note}</div> : null}
    </div>
  );
}
