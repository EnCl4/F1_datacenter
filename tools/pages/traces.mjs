// Values of a lap by metre, read from the server's trace, for the expected values.

export const traceOf = (api, lap) => api.once(`sessions/${lap.session_uid}/laps/${lap.lap_number}/trace`);

/** `line[m]` is the value at metre m, NaN where the lap has none. */
export function byMetre(metres, values) {
  const line = new Array(Math.round(Math.max(...metres)) + 1).fill(NaN);
  metres.forEach((metre, i) => {
    if (values?.[i] !== null && values?.[i] !== undefined) line[Math.round(metre)] = values[i];
  });
  return line;
}

/** Milliseconds since the line at any place, straight between the known metres. */
export function clockOf(trace) {
  const line = byMetre(trace.channels.distance_m, trace.channels.time_ms);
  const known = line.map((ms, metre) => [metre, ms]).filter(([, ms]) => !Number.isNaN(ms));
  const at = (value, from, to) => {
    let [a, b] = [0, known.length - 1];
    if (value <= known[a][from]) return known[a][to];
    if (value >= known[b][from]) return known[b][to];
    while (b - a > 1) {
      const middle = (a + b) >> 1;
      if (known[middle][from] <= value) a = middle;
      else b = middle;
    }
    const share = (value - known[a][from]) / (known[b][from] - known[a][from] || 1);
    return known[a][to] + share * (known[b][to] - known[a][to]);
  };
  return { ms: (metre) => at(metre, 0, 1), metre: (ms) => at(ms, 1, 0), last: known.at(-1)[0] };
}

/**
 * The counting lap of a drive to look at: traced, not the reference, and with the largest
 * loss in any zone, so that there is something to see.
 */
export async function lapToCheck(api, drive) {
  const zones = await api.once(`sessions/${drive.session_uid}/zones`);
  const worst = (lap) => Math.max(...lap.zones.map((z) => z.loss_ms ?? -Infinity));
  const lap = zones.laps
    .filter((l) => l.counts && l.lap_number !== zones.reference?.lap_number)
    .sort((a, b) => worst(b) - worst(a))[0];
  if (!lap) return null;
  return {
    session_uid: drive.session_uid,
    lap_number: lap.lap_number,
    values: lap.zones,
    best: zones.reference,
    zones: zones.zones,
  };
}
