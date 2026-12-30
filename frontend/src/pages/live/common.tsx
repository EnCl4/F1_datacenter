/** What the parts of the live page share: the store, and how they follow it. */
import { createContext, useContext, useEffect, useLayoutEffect, useRef, useSyncExternalStore } from "react";
import { calm } from "../../draw/base";
import type { LiveStore } from "../../live/stream";
import { tyreName } from "../../live/types";

export const Store = createContext<LiveStore>(null!);
export const useStore = () => useContext(Store);

/**
 * What `select` takes from the store. The part is drawn again only when that changes, so
 * `select` must give the very same thing twice for the same state.
 */
export function useLive<T>(select: (store: LiveStore) => T): T {
  const store = useStore();
  return useSyncExternalStore(store.subscribe, () => select(store));
}

/**
 * For what changes 20 times a second: `write` puts it into the page without React, also
 * after each drawing of React. Nothing is written into a hidden tab.
 */
export function useWrite(write: (store: LiveStore) => void): void {
  const store = useStore();
  const latest = useRef(write);
  latest.current = write;
  useLayoutEffect(() => latest.current(store));
  useEffect(() => {
    const run = () => {
      if (!document.hidden) latest.current(store);
    };
    const off = store.subscribe(run);
    document.addEventListener("visibilitychange", run);
    return () => {
      off();
      document.removeEventListener("visibilitychange", run);
    };
  }, [store]);
}

/**
 * `draw` for every picture of the screen, which the browser stops while the tab is hidden.
 * With reduced motion, only when something arrives; then `now` is Infinity, and nothing is
 * drawn between two messages.
 */
export function useFrames(draw: (store: LiveStore, now: number) => void): void {
  const store = useStore();
  const latest = useRef(draw);
  latest.current = draw;
  useEffect(() => {
    if (calm()) {
      const run = () => {
        if (!document.hidden) latest.current(store, Infinity);
      };
      run();
      return store.subscribe(run);
    }
    let frame = requestAnimationFrame(function loop(now) {
      if (!document.hidden) latest.current(store, now);
      frame = requestAnimationFrame(loop);
    });
    return () => cancelAnimationFrame(frame);
  }, [store]);
}

/** Cars are drawn this much later than they came, so that there is always a next place. */
const LATE_MS = 50;

/** How far between the message before the last one (0) and the last one (1) to draw. */
export function between(store: LiveStore, now: number): number {
  const span = store.fast_at - store.before_at;
  const t = store.data.fast?.t ?? null;
  const t_before = store.before?.t ?? null;
  // After a silence or a flashback, the cars are just where the game puts them.
  if (!store.before || span <= 0 || span > 500 || (t !== null && t_before !== null && t < t_before)) {
    return 1;
  }
  return Math.max(0, Math.min(1, (now - LATE_MS - store.before_at) / span));
}

export const write = (element: Element | null | undefined, text: string): void => {
  if (element && element.textContent !== text) element.textContent = text;
};

export const set = (element: Element | null | undefined, name: string, value: string | number): void => {
  const text = String(value);
  if (element && element.getAttribute(name) !== text) element.setAttribute(name, text);
};

const LETTERS: Record<number, string> = {
  16: "S", 17: "M", 18: "H", 7: "I", 8: "W", 19: "SS", 20: "S", 21: "M", 22: "H", 15: "W",
};

/** The tyre's letter in a ring of its colour. */
export function TyreMark({ type }: { type: number | null | undefined }) {
  const name = tyreName(type);
  if (!name) return null;
  const letter = LETTERS[type!];
  return (
    <span className={`ty ty-${letter.toLowerCase()}`} title={name} role="img" aria-label={name}>
      {letter}
    </span>
  );
}
