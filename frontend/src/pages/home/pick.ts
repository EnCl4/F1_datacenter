/** What Home picks out of the server's answers. No JSX: `npm test` loads this file. */
import type { CircuitBest, Drive, Zone } from "../../calls.ts";
import { newestWithCountingLap, newestWithFullLap } from "../../drives.ts";
import { EQUAL_BELOW_MS } from "../../format.ts";

/** The drive at the top: the newest with a counting lap, else the newest with a full lap. */
export const headlineDrive = (drives: readonly Drive[]): Drive | null =>
  newestWithCountingLap(drives) ?? newestWithFullLap(drives);

/**
 * The zone with the highest usual loss (R3.1). A loss too small to be written as a number
 * is no loss, and then there is no zone to work on.
 */
export function zoneToWorkOn(zones: readonly Zone[]): (Zone & { usual_loss_ms: number }) | null {
  let found: (Zone & { usual_loss_ms: number }) | null = null;
  for (const zone of zones) {
    const loss = zone.usual_loss_ms;
    if (loss === null || loss < EQUAL_BELOW_MS) continue;
    if (!found || loss > found.usual_loss_ms) found = { ...zone, usual_loss_ms: loss };
  }
  return found;
}

/** The fastest of a circuit's best laps, or null when none counts. */
export const fastestBest = (best: readonly CircuitBest[]): CircuitBest | null =>
  best.reduce<CircuitBest | null>(
    (found, b) => (!found || b.lap_time_ms < found.lap_time_ms ? b : found),
    null,
  );
