import type { ReactNode } from "react";
import type { Answer } from "../calls";

/** An answer of `useAnswer`: what `children` draws from it, else why there is nothing yet. */
export function Shown<T>({
  answer,
  children,
}: {
  answer: Answer<T>;
  children: (data: T) => ReactNode;
}) {
  if (answer.data !== null) return <>{children(answer.data)}</>;
  if (answer.error) {
    return (
      <p className="error" role="alert">
        {answer.error.message}
      </p>
    );
  }
  return (
    <p className="m" role="status">
      {answer.loading ? "Loading…" : ""}
    </p>
  );
}
