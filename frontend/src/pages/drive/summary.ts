/**
 * What After the drive chooses from the server's answers. It works out no number about
 * driving. No JSX here: `npm test` loads this file.
 */
import type { LapRow, Zone } from "../../calls.ts";
import { EQUAL_BELOW_MS } from "../../format.ts";

/** The zones by usual loss, the largest first; zones without one go last. */
export const rankZones = (zones: readonly Zone[]): Zone[] =>
  [...zones].sort((a, b) => (b.usual_loss_ms ?? -Infinity) - (a.usual_loss_ms ?? -Infinity));

/** The zone to work on: the first of the ranking, if it costs time that isn't "equal". */
export function firstToWorkOn(zones: readonly Zone[]): (Zone & { usual_loss_ms: number }) | null {
  const top = rankZones(zones)[0];
  const loss = top?.usual_loss_ms;
  return top && loss != null && loss >= EQUAL_BELOW_MS ? { ...top, usual_loss_ms: loss } : null;
}

/** The chart of lap times reaches at least this far below the fastest lap. */
export const CHART_SPAN_MS = 3200;

/**
 * The laps of the chart: every full lap (R4.3), and the ends of its scale. Every counting
 * lap fits; slower ones, such as pit and safety car laps, sit at the bottom.
 */
export function lapTimes(rows: readonly LapRow[]) {
  const full = rows.filter((r): r is LapRow & { lap_time_ms: number } => r.lap_time_ms !== null);
  const fastest = full.length ? Math.min(...full.map((r) => r.lap_time_ms)) : 0;
  const counting = full.filter((r) => r.counts).map((r) => r.lap_time_ms);
  const slowest = Math.max(fastest + CHART_SPAN_MS, ...counting);
  return { full, fastest, slowest, cut: full.some((r) => r.lap_time_ms > slowest) };
}
