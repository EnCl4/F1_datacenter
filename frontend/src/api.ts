/**
 * The calls to the library: design 4.1 to 4.5 and the routes of 5.6.
 * In the last step this file becomes `api.ts`.
 *
 * Times are whole milliseconds, distances are metres from the start line, and `null`
 * means "not known".
 *
 * How a page reads data:
 *
 *   const zones = useAnswer(ask.zones(drive.session_uid));
 *   zones.data     // the answer, or null while there is none
 *   zones.error    // an ApiError with the server's text, or null
 *   zones.loading  // true while an answer is on the way
 *
 * Answers are kept in memory until `library_revision` changes or a drive is deleted
 * (`forgetAnswers`). After that, each page reads again and keeps the old answer on the
 * screen meanwhile. An answer for an older question is never shown.
 */
import { useEffect, useRef, useState, useSyncExternalStore } from "react";

/** A session without a game was driven in F1 23: older files don't say it. */
export type Game = "f1_23" | "assetto_corsa";

// --- the recorder and the processing (/status) ------------------------------------------

/** Drives that are saved but that this version can't show yet, by game and type. */
export interface Waiting {
  game: Game;
  session_type_name: string;
  drives: number;
}

/** The library processing new recordings while it is open. */
export interface Processing {
  running: boolean;
  done: number;
  total: number;
  /** Grows each time a session is put in place; a change means the list is out of date. */
  library_revision: number;
  problems: { name: string; message: string }[];
}

export interface RecorderState {
  recording: boolean;
  state: string;
  stale: boolean;
  loss_pct: number;
  free_disk_gb: number | null;
  message: string | null;
  session: {
    uid: string;
    track_id: number;
    session_type: number;
    current_lap: number;
    started_late: boolean;
  } | null;
  /** Missing from a server that doesn't report processing. */
  processing?: Processing;
  waiting?: Waiting[];
}

// --- drives (/sessions) ----------------------------------------------------------------

/** One row of the list of drives. */
export interface Drive {
  session_uid: string;
  game: Game;
  started_at: string;
  track_id: number;
  track_name: string;
  track_length_m: number;
  session_type: number;
  session_type_name: string;
  /** "race", "qualifying", "practice", "time_trial" or "unknown". */
  session_category: string;
  formula: number;
  /** Design 4.5. Show it with every best lap (R11.3). */
  car_type_name: string;
  /** Only Assetto Corsa: the name of the car model, as are the next four. */
  car_name: string | null;
  track_layout: string | null;
  /** 1 is the full grip. */
  grip: number | null;
  wind_kmh: number | null;
  /** `false`: the game's file with the assists couldn't be read. */
  assists_known: boolean | null;
  /** Only races of Assetto Corsa: the place at the start. */
  start_position?: number | null;
  duration_s: number;
  total_laps: number;
  /** Rows of the lap table, with the unfinished lap. */
  num_laps: number;
  /** Laps with a lap time. */
  num_full_laps: number;
  num_counting_laps: number;
  best_lap_ms: number | null;
  best_lap_number: number | null;
  weather_name: string | null;
  air_temp_c: number | null;
  track_temp_c: number | null;
  /** `null` in Assetto Corsa when there were no other cars. */
  ai_difficulty: number | null;
  assists_summary: string;
  ended_naturally: boolean;
  end_reason: string;
  started_late: boolean;
  loss_pct: number;
  incomplete: boolean;
  starred: boolean;
}

export interface DriveDetail extends Drive {
  assists: Record<string, number>;
  conditions: { weather_name: string; air_temp_c: number; track_temp_c: number };
  /** More than 1 when the recorder was restarted during the session. */
  recording_parts: number;
}

export interface LapRow {
  lap_number: number;
  stint_index: number | null;
  lap_time_ms: number | null;
  sector1_ms: number | null;
  sector2_ms: number | null;
  sector3_ms: number | null;
  valid: boolean;
  counts: boolean;
  exclusion_reason: string | null;
  is_in_lap: boolean;
  is_out_lap: boolean;
  pit_status: number;
  tyre_visual_compound_name: string;
  tyre_age_laps: number;
  tyre_wear_rl: number | null;
  tyre_wear_rr: number | null;
  tyre_wear_fl: number | null;
  tyre_wear_fr: number | null;
  car_position: number;
  penalties_s: number;
  corner_cutting_warnings: number;
  /** Without one, the lap has no charts. */
  has_trace: boolean;
  /* Only Assetto Corsa; missing or `null` for F1 23. */
  off_track_ms?: number | null;
  /** Every sector of the circuit; `null` is one that isn't known. */
  sectors_ms?: (number | null)[] | null;
  num_pit_stops?: number | null;
  /** In a race: the time in the pit box of the stops that began on this lap. */
  pit_box_ms?: number | null;
}

export interface StintRow {
  stint_index: number;
  start_lap: number;
  end_lap: number | null;
  tyre_visual_compound_name: string;
  tyre_actual_compound_name: string;
  num_laps: number;
}

// --- laps, traces and comparing --------------------------------------------------------

export interface LapKey {
  session_uid: string;
  lap_number: number;
}

type Column = (number | null)[];

export type Wheel = "fl" | "fr" | "rl" | "rr";
export const WHEELS: readonly Wheel[] = ["fl", "fr", "rl", "rr"];
export const WHEEL_NAMES: Record<Wheel, string> = {
  fl: "Front left",
  fr: "Front right",
  rl: "Rear left",
  rr: "Rear right",
};

/** One column per channel, one value per metre; `null` marks a recording gap. */
export interface TraceChannels {
  distance_m: number[];
  time_ms: Column;
  speed_kph: Column;
  throttle: Column;
  brake: Column;
  steer: Column;
  gear: Column;
  rpm: Column;
  drs: Column;
  g_lat: Column;
  g_lon: Column;
  x: Column;
  z: Column;
}

/** Missing from the traces of a session that was processed before they existed. */
export type ExtraTraceChannels = {
  [W in Wheel as `tyre_surface_${W}` | `tyre_inner_${W}` | `brake_${W}` | `pressure_${W}`]?: Column;
} & {
  /* Only Assetto Corsa: the inner and outer part of the surface; `tyre_surface_` is its middle. */
  [W in Wheel as `tyre_surface_in_${W}` | `tyre_surface_out_${W}`]?: Column;
} & {
  gap_ahead_ms?: Column;
  /** 1 while any wheel is off the track, else 0. */
  off_track?: Column;
};

export type ChannelKey = keyof TraceChannels | keyof ExtraTraceChannels;

export interface LapTrace {
  game?: Game;
  session_uid: string;
  lap_number: number;
  track_id: number;
  track_name: string;
  track_length_m: number;
  lap_time_ms: number | null;
  counts: boolean;
  exclusion_reason: string | null;
  /** Distances where the sectors from the second on begin. */
  sectors_m: number[];
  channels: TraceChannels & ExtraTraceChannels;
}

export interface LapContext {
  game?: Game;
  session_uid: string;
  lap_number: number;
  started_at: string;
  session_type_name: string;
  car_type_name: string;
  formula: number;
  assists_summary: string | null;
  tyre: string | null;
  tyre_age_laps: number | null;
  fuel_in_tank_start: number | null;
  weather_name: string | null;
  track_temp_c: number | null;
  ai_difficulty: number | null;
  counts: boolean;
  exclusion_reason: string | null;
  /* Only Assetto Corsa. */
  assists_known?: boolean;
  /** Wear of the most worn tyre when the lap started. */
  tyre_wear_start_pct?: number | null;
  air_temp_c?: number | null;
  grip?: number | null;
}

export interface CompareContext {
  lap: LapContext;
  reference: LapContext;
  /** Names of the LapContext fields whose values differ between the two laps. */
  differs: string[];
  /** Only Assetto Corsa: conditions that neither lap knows. */
  not_known?: string[];
}

export interface CompareResult {
  lap: LapTrace;
  reference: LapTrace;
  /** Positive: the lap is behind the reference at that distance. */
  gap: { distance_m: number[]; gap_ms: Column };
  context: CompareContext;
}

/** `/laps?track_id=`: every lap at a circuit, for "Compare with…". */
export interface TrackLapRow {
  session_uid: string;
  started_at: string;
  session_type_name: string;
  car_type_name: string;
  lap_number: number;
  lap_time_ms: number | null;
  counts: boolean;
  exclusion_reason: string | null;
  /** Only Assetto Corsa. */
  off_track_ms?: number | null;
  has_trace: boolean;
}

// --- zones (design 4.1) -----------------------------------------------------------------

export interface Zone {
  number: number;
  start_m: number;
  slowest_m: number;
  end_m: number;
  /** `null` with fewer than 3 full laps, as are the next two. */
  usual_loss_ms: number | null;
  brake_spread_m: number | null;
  typical_lap: number | null;
}

/** What one lap did in one zone. */
export interface ZoneValues {
  number: number;
  brake_start_m: number | null;
  slowest_kph: number | null;
  slowest_at_m: number | null;
  full_throttle_m: number | null;
  later_kph: number | null;
}

export interface ZoneLapValues extends ZoneValues {
  loss_ms: number | null;
  sentence: string | null;
}

export interface ZoneLap {
  lap_number: number;
  counts: boolean;
  zones: ZoneLapValues[];
}

export interface ZonesResult {
  /** The lap that defines the zones of this circuit and car type. `null`: no lap counts there,
      and there are no zones. */
  defined_by: LapKey | null;
  /** `null` if the drive has no full lap with a trace. */
  reference: (LapKey & { lap_time_ms: number }) | null;
  full_laps: number;
  /** `false` with fewer than 3 full laps (R4.5). */
  enough_laps: boolean;
  best_zones_joined_ms: number | null;
  /** How much faster that is than the best lap. */
  best_zones_gain_ms: number | null;
  zones: Zone[];
  /** Every full lap with a trace. */
  laps: ZoneLap[];
  reference_zones: ZoneValues[];
}

// --- the race (design 4.2) ----------------------------------------------------------------

export interface RaceCar {
  car_idx: number;
  name: string;
  is_player: boolean;
  place: number | null;
  best_lap_ms: number | null;
  fastest_of_race: boolean;
  stints: string;
  out_on_lap: number | null;
  /** `null` if it isn't known; minus means the car is ahead by laps. */
  laps_behind: number | null;
  gap_ms: number | null;
  lap_ms: Column;
  position: Column;
  /** Minus: ahead of you. */
  to_you_ms: Column;
  usual_pace_ms: number | null;
  you_faster_laps: number;
  laps_compared: number;
}

export interface RaceEvent {
  lap_number: number;
  kind: "overtake" | "penalty" | "fastest" | "retired" | "winner";
  car_idx: number | null;
  other_idx: number | null;
  about_you: "gained" | "lost" | "other" | null;
  text: string;
}

export interface RaceResult {
  finished: boolean;
  laps_recorded: number;
  total_laps: number;
  line_position: number | null;
  final_position: number | null;
  penalties_s: number | null;
  pit_laps: number[];
  /** `null` when no lap was finished. */
  start_rival: number | null;
  cars: RaceCar[];
  tyres: { from_lap: number; to_lap: number; tyre: string }[];
  conditions: { from_lap: number; weather: string; track_temp_c: number; air_temp_c: number }[];
  safety_car_laps: number[];
  events: RaceEvent[];
}

// --- circuits (design 4.3) ------------------------------------------------------------------

export interface CircuitBest {
  session_uid: string;
  lap_number: number;
  lap_time_ms: number;
  session_type_name: string;
  car_type_name: string;
}

export interface Circuit {
  game: Game;
  track_id: number;
  track_name: string;
  length_m: number;
  /** Drives with a full lap. */
  drives: number;
  last_at: string;
  /** One `[x, z]` point every 32 m. North up: x goes right, z goes down. */
  outline: [number, number][];
  /** One row for each session type and car type. */
  best: CircuitBest[];
}

// --- setups (design 4.4) -----------------------------------------------------------------

/** A run of laps with the same setup. */
export interface SetupRun {
  session_uid: string;
  /** The same for equal setups in the whole library. */
  setup_id: string;
  from_lap: number;
  to_lap: number;
  /** The fields of the game's CarSetupData, by name. */
  values: Record<string, number>;
}

export interface Setups {
  items: SetupRun[];
  /** Drives that haven't been processed again yet. */
  waiting: number;
}

// --- the car (today's routes) ------------------------------------------------------------

type PerWheel<P extends string> = { [W in Wheel as `${P}_${W}`]: number | null };
/** Only Assetto Corsa gives these: the inner and outer part of the tyre's surface. */
type Sides = Partial<
  PerWheel<"tyre_surface_in_avg"> &
    PerWheel<"tyre_surface_in_max"> &
    PerWheel<"tyre_surface_out_avg"> &
    PerWheel<"tyre_surface_out_max">
>;

/** One row per lap. Wheel columns are always suffixed, never positional. */
export type LapCarRow = Sides &
  PerWheel<"tyre_surface_avg"> &
  PerWheel<"tyre_surface_max"> &
  PerWheel<"tyre_inner_avg"> &
  PerWheel<"tyre_inner_max"> &
  PerWheel<"brake_avg"> &
  PerWheel<"brake_max"> &
  PerWheel<"pressure_avg"> & {
    lap_number: number;
    engine_temp_max: number | null;
    tyre_change_in_lap: boolean;
    ers_start_mj: number | null;
    ers_end_mj: number | null;
    ers_deployed_mj: number | null;
    ers_harvested_mj: number | null;
    /** harvested - deployed; negative = deficit. */
    ers_balance_mj: number | null;
    ers_modes: string | null;
    fuel_start_kg: number | null;
    fuel_end_kg: number | null;
    fuel_used_kg: number | null;
    fuel_mix: string | null;
    brake_bias: string | null;
    settings_changed: boolean;
    damage_front_left_wing: number | null;
    damage_front_right_wing: number | null;
    damage_rear_wing: number | null;
    damage_floor: number | null;
    damage_diffuser: number | null;
    damage_sidepod: number | null;
    damage_gearbox: number | null;
    damage_engine: number | null;
    damage_increased: boolean;
    /** Only Assetto Corsa: the game's own five values, of a scale that isn't known. */
    car_damage?: number[] | null;
    excursions: number | null;
    excursion_m: number | null;
    drs_pct: number | null;
    position_at_line: number | null;
    /** Null when P1. */
    gap_ahead_ms_at_line: number | null;
    corner_warnings: number | null;
    penalties_s: number | null;
  };

export interface ExcursionRow {
  lap_number: number;
  start_m: number;
  length_m: number;
  /** e.g. "fl,fr" */
  wheels: string;
  /** e.g. "grass"; `null` if the game doesn't say. */
  surface: string | null;
  session_time_s: number;
}

export interface TyreSetRow {
  set_index: number;
  actual_compound: string;
  visual_compound: string;
  wear_pct: number;
  available: boolean;
  fitted: boolean;
  /** The game's estimate against the fitted set; negative = faster. */
  lap_delta_ms: number | null;
  life_span: number | null;
  usable_life: number | null;
}

/** What stays of a deleted drive, for the Month page (feature 009, design 4.4 and 4.5). */
export interface DeletedDrive {
  session_uid: string;
  game: Game;
  started_at: string;
  track_id: number;
  track_name: string;
  session_type: number;
  session_type_name: string;
  duration_s: number;
  full_laps: number;
}

export interface DeleteResult {
  deleted: boolean;
  session_uid: string;
  removed: string[];
  left_behind: string[];
}

// --- errors ---------------------------------------------------------------------------

export const NOT_RUNNING = "The library isn't running. Open it from the desktop.";

/**
 * An API error. `message` is the server's own text, verbatim (it is written for the
 * driver). `code` is the machine code, e.g. trace_unavailable, busy, partial_delete.
 */
export class ApiError extends Error {
  readonly code: string | null;
  readonly status: number;
  readonly removed: string[];
  readonly leftBehind: string[];

  constructor(
    message: string,
    status: number,
    code: string | null,
    removed: string[] = [],
    leftBehind: string[] = [],
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.removed = removed;
    this.leftBehind = leftBehind;
  }
}

export const asApiError = (error: unknown): ApiError =>
  error instanceof ApiError
    ? error
    : new ApiError(error instanceof Error ? error.message : String(error), 0, null);

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
}

interface ErrorBody {
  error?: { code?: string; message?: string; removed?: unknown; left_behind?: unknown };
  removed?: unknown;
  left_behind?: unknown;
}

/** Errors arrive as {error:{code,message}}; partial_delete also lists what went and stayed. */
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(NOT_RUNNING, 0, "no_library");
  }
  const failed = () => `request failed: ${response.status}`;
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as ErrorBody | null;
    throw new ApiError(
      body?.error?.message ?? failed(),
      response.status,
      body?.error?.code ?? null,
      stringList(body?.error?.removed ?? body?.removed),
      stringList(body?.error?.left_behind ?? body?.left_behind),
    );
  }
  return (response.json() as Promise<T>).catch(() => {
    throw new ApiError(failed(), response.status, null);
  });
}

// --- memory ------------------------------------------------------------------------------

interface Kept {
  answer: Promise<unknown>;
  value?: unknown;
}

const memory = new Map<string, Kept>();

/** One lap with its values at every metre is up to 4 MB, and a race can have 71 of them. */
const LAPS_KEPT = 12;
const isLap = (path: string) => /\/trace$|^\/compare/.test(path);
let generation = 0;
const forgetListeners = new Set<() => void>();

/** Empty the memory. Everything that is on the screen is read again. */
export function forgetAnswers(): void {
  memory.clear();
  generation += 1;
  for (const listener of forgetListeners) listener();
}

function remembered<T>(path: string): Promise<T> {
  let entry = memory.get(path);
  if (!entry) {
    const made: Kept = { answer: request<T>(path) };
    memory.set(path, made);
    if (isLap(path)) {
      const laps = [...memory.keys()].filter(isLap);
      for (const old of laps.slice(0, -LAPS_KEPT)) memory.delete(old);
    }
    made.answer.then(
      (value) => {
        made.value = value;
      },
      () => {
        // A failure isn't kept: the next one who asks tries again.
        if (memory.get(path) === made) memory.delete(path);
      },
    );
    entry = made;
  }
  return entry.answer as Promise<T>;
}

/** Something a page can ask. `key` names it; two different questions need different keys. */
export interface Question<T> {
  key: string;
  load: () => Promise<T>;
}

function question<T>(path: string): Question<T> {
  return { key: path, load: () => remembered<T>(path) };
}

const enc = encodeURIComponent;
const drive = (uid: string) => `/sessions/${enc(uid)}`;
const ref = (lap: LapKey) => `${lap.session_uid}:${lap.lap_number}`;

/**
 * Every question the pages ask. For several at once, make a `Question` of your own:
 * `{ key: "tyres " + …, load: () => Promise.all([ask.trace(a).load(), …]) }`.
 */
export const ask = {
  /** All drives, newest first. The shell asks this and hands the list to the pages. */
  drives: () => question<{ total: number; items: Drive[] }>("/sessions?limit=5000"),
  drive: (uid: string) => question<DriveDetail>(drive(uid)),
  laps: (uid: string) => question<{ items: LapRow[] }>(`${drive(uid)}/laps`),
  stints: (uid: string) => question<{ items: StintRow[] }>(`${drive(uid)}/stints`),
  trace: (lap: LapKey) =>
    question<LapTrace>(`${drive(lap.session_uid)}/laps/${lap.lap_number}/trace`),
  /** Without a reference: the best counting lap of the lap's drive. */
  compare: (lap: LapKey, reference?: LapKey) =>
    question<CompareResult>(
      `/compare?lap=${ref(lap)}${reference ? `&reference=${ref(reference)}` : ""}`,
    ),
  lapsAtTrack: (trackId: number) =>
    question<{ items: TrackLapRow[] }>(`/laps?track_id=${trackId}`),
  /** Without a reference: the best lap of the drive. */
  zones: (uid: string, reference?: LapKey) =>
    question<ZonesResult>(`${drive(uid)}/zones${reference ? `?reference=${ref(reference)}` : ""}`),
  excursions: (uid: string) => question<{ items: ExcursionRow[] }>(`${drive(uid)}/excursions`),
  car: (uid: string) => question<{ laps: LapCarRow[] }>(`${drive(uid)}/car`),
  tyreSets: (uid: string) => question<{ items: TyreSetRow[] }>(`${drive(uid)}/tyre-sets`),
  race: (uid: string) => question<RaceResult>(`${drive(uid)}/race`),
  circuits: () => question<{ items: Circuit[] }>("/circuits"),
  setups: () => question<Setups>("/setups"),
  /** Newest first, without drives that are in the library. */
  deletedDrives: () => question<{ items: DeletedDrive[] }>("/deleted-drives"),
};

/** Never kept: it is asked again and again. */
export const getStatus = () => request<RecorderState>("/status");

/**
 * One of the two writes of the app: permanently deletes a drive AND its original recording.
 * `confirm` is the circuit name as the driver typed it; the server checks it itself.
 * The window that calls this empties the memory, after it has left the drive.
 */
export const deleteDrive = (uid: string, confirm: string) =>
  request<DeleteResult>(`${drive(uid)}?confirm=${enc(confirm)}`, { method: "DELETE" });

/** The other write: removes the note of a deleted drive for good. The page asks first. */
export const removeNote = (uid: string) =>
  request<{ removed: boolean }>(`/deleted-drives/${enc(uid)}`, { method: "DELETE" });

// --- the hook -----------------------------------------------------------------------------

export interface Answer<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
}

function onForget(listener: () => void): () => void {
  forgetListeners.add(listener);
  return () => forgetListeners.delete(listener);
}

/** The answer to a question. `null` asks nothing. */
export function useAnswer<T>(asked: Question<T> | null): Answer<T> {
  const now = useSyncExternalStore(onForget, () => generation);
  const key = asked?.key ?? null;
  const latest = useRef(asked);
  latest.current = asked;
  const [state, setState] = useState<{
    key: string;
    generation: number;
    data: T | null;
    error: ApiError | null;
  } | null>(null);

  useEffect(() => {
    if (key === null) return;
    let replaced = false;
    latest.current!.load().then(
      (data) => {
        if (!replaced) setState({ key, generation: now, data, error: null });
      },
      (error: unknown) => {
        if (replaced) return;
        setState((before) => {
          // Reading the same thing again failed: what is on the screen stays.
          const data = before?.key === key ? before.data : null;
          return { key, generation: now, data, error: data === null ? asApiError(error) : null };
        });
      },
    );
    return () => {
      replaced = true;
    };
  }, [key, now]);

  const kept = key === null ? undefined : (memory.get(key)?.value as T | undefined);
  const mine = state !== null && state.key === key ? state : null;
  return {
    data: kept ?? mine?.data ?? null,
    error: kept === undefined ? (mine?.error ?? null) : null,
    loading: key !== null && kept === undefined && mine?.generation !== now,
  };
}
