/**
 * The place on the lap that is pointed at, in metres from the start line. Charts, map and
 * replay listen to it and move only their own mark, without React (design D12).
 */
export interface Cursor {
  get(): number;
  set(metre: number): void;
  /** Calls `listener` now and at every change. Returns the function that stops it. */
  on(listener: (metre: number) => void): () => void;
}

export function makeCursor(start = 0): Cursor {
  let place = start;
  const listeners = new Set<(metre: number) => void>();
  return {
    get: () => place,
    set(metre) {
      if (metre === place || !Number.isFinite(metre)) return;
      place = metre;
      for (const listener of [...listeners]) listener(place);
    },
    on(listener) {
      listeners.add(listener);
      listener(place);
      return () => void listeners.delete(listener);
    },
  };
}

/** The one all pages share. It starts a little after the line, so that both can be seen. */
export const cursor = makeCursor(480);
