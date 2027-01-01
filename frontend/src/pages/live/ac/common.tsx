/** What both views of Assetto Corsa share: the name of the drive and the fast numbers. */
import { useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { MISSING, signed } from "../../../format";
import { known } from "../../../live/types";
import { set, useLive, useWrite, write } from "../common";
import { momentTime } from "../words";
import { headerWords } from "./words";

/** Game, circuit and kind, and the car, in the header of the app (R3.1). */
export function Title() {
  const drive = useLive((s) => s.ac.drive);
  const [slot, setSlot] = useState<Element | null>(null);
  useLayoutEffect(() => setSlot(document.getElementById("live-of")), []);
  if (!slot) return null;
  const { where, car } = headerWords(drive);
  return createPortal(
    <p title={[where, car].filter(Boolean).join(", ")}>
      <span>{where}</span> <span className="m">{car}</span>
    </p>,
    slot,
  );
}

/** Below half of the last digit shown, neither lost nor gained. */
const EVEN_MS = 5;

/** The difference to the reference lap, written 20 times a second without React. */
export function Difference({ className = "x" }: { className?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const value = useRef<HTMLSpanElement>(null);
  const unit = useRef<HTMLElement>(null);
  useWrite((store) => {
    const ms = store.ac.fast?.delta_ms ?? null;
    write(value.current, known(ms) ? signed(ms / 1000, 2) : MISSING);
    write(unit.current, known(ms) ? "s" : "");
    const tone = !known(ms) || Math.abs(ms) < EVEN_MS ? "" : ms > 0 ? " lo" : " ga";
    set(box.current, "class", className + tone);
  });
  return (
    <div ref={box} data-v="difference">
      <span ref={value} />
      <small ref={unit} />
    </div>
  );
}

/** The expected lap time, "–" without one. `before` is written in front of it. */
export function Expected({ className, before = "" }: { className: string; before?: string }) {
  const element = useRef<HTMLDivElement>(null);
  useWrite((store) => write(element.current, before + momentTime(store.ac.fast?.expect_ms)));
  return <div ref={element} className={className} data-v="expected" />;
}
