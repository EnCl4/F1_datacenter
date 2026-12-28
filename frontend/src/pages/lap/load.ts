/** The answers that the Lap page draws together, so that it never mixes two laps. */
import { useRef } from "react";
import {
  ask,
  useAnswer,
  type Answer,
  type CompareResult,
  type ExcursionRow,
  type LapKey,
  type LapTrace,
  type Question,
  type ZonesResult,
} from "../../calls";
import { sameLap } from "./choices";

export interface LapView {
  lap: LapTrace;
  /** The rest is `null` for a lap alone. */
  reference: LapTrace | null;
  gap: CompareResult["gap"] | null;
  context: CompareResult["context"] | null;
  zones: ZonesResult;
  offTrack: ExcursionRow[];
}

const name = (lap: LapKey) => `${lap.session_uid}:${lap.lap_number}`;

/** `best` is the reference that the server's zones have by themselves. */
function question(
  lap: LapKey,
  reference: LapKey | null,
  best: LapKey | null,
  known: LapTrace | undefined,
): Question<LapView> {
  const own = !reference || sameLap(reference, best);
  const traces = async (): Promise<Pick<LapView, "lap" | "reference" | "gap" | "context">> =>
    reference
      ? ask.compare(lap, reference).load()
      : { lap: known ?? (await ask.trace(lap).load()), reference: null, gap: null, context: null };
  const load = async (): Promise<LapView> => {
    const [drawn, zones, excursions] = await Promise.all([
      traces(),
      ask.zones(lap.session_uid, own ? undefined : reference).load(),
      ask.excursions(lap.session_uid).load(),
    ]);
    const offTrack = excursions.items.filter((place) => place.lap_number === lap.lap_number);
    return { ...drawn, zones, offTrack };
  };
  return { key: `lap ${name(lap)} against ${reference ? name(reference) : "none"}`, load };
}

/**
 * What to draw for a lap. While another one is on its way, the one before stays on the
 * screen. The lap of a comparison isn't asked for again when it is shown alone.
 */
export function useLapView(lap: LapKey | null, reference: LapKey | null, best: LapKey | null) {
  const shown = useRef<LapView | null>(null);
  const before = shown.current?.reference ? [shown.current.lap, shown.current.reference] : [];
  const known = before.find((trace) => sameLap(trace, lap));
  const answer: Answer<LapView> = useAnswer(lap && question(lap, reference, best, known));
  if (answer.data) shown.current = answer.data;
  return { view: shown.current, error: answer.error, loading: answer.loading };
}
