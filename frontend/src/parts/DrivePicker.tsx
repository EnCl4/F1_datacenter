/**
 * The chosen drive at the top of After the drive, Lap, Car and Race, and the list to
 * choose another one (R2).
 */
import { memo, useEffect, useMemo, useRef } from "react";
import { ask, useAnswer, type Circuit, type Drive } from "../api";
import * as drivesOf from "../drives";
import * as format from "../format";
import { commonScale } from "../draw/geometry";
import { Outline } from "../draw/Map";
import { DriveConditions } from "./Conditions";
import { Marks } from "./Marks";
import { Toggles } from "./Toggles";

const TYPES = [
  ["", "All"],
  ["race", "Race"],
  ["qualifying", "Qualifying"],
  ["practice", "Practice"],
  ["time_trial", "Time trial"],
] as const;

interface PickerProps {
  drives: readonly Drive[];
  drive: Drive;
  open: boolean;
  onOpen: (open: boolean) => void;
  filter: drivesOf.DriveFilter;
  onFilter: (filter: drivesOf.DriveFilter) => void;
  onChoose: (uid: string) => void;
  onDelete: (drive: Drive) => void;
}

export function DrivePicker(props: PickerProps) {
  const { drives, drive, open, onOpen, onChoose } = props;
  const toggle = useRef<HTMLButtonElement>(null);
  const earlier = drivesOf.earlierDrive(drives, drive);
  const later = drivesOf.laterDrive(drives, drive);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: globalThis.KeyboardEvent) => {
      // A window over the page takes Escape for itself.
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (document.querySelector("dialog[open]")) return;
      onOpen(false);
      toggle.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpen]);

  const choose = (uid: string) => {
    // The list closes under the focus: give it to the button that opens it.
    if (open) toggle.current?.focus();
    onOpen(false);
    onChoose(uid);
  };

  return (
    <div className="pick">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <button
          ref={toggle}
          type="button"
          className="sesb"
          aria-expanded={open}
          onClick={() => onOpen(!open)}
        >
          <span className="big r">{drive.track_name}</span>
          <span>
            {format.gameName(drive.game)}, {format.sessionType(drive.session_type_name)},{" "}
            {format.dayLong(drive.started_at)} at{" "}
            {format.clock(drive.started_at)}
            {drive.car_type_name ? `, ${drive.car_type_name}` : ""}
          </span>
          <span className="m">{open ? "Close ▴" : "Choose a drive ▾"}</span>
        </button>
        <div className="row">
          <button
            type="button"
            className="s"
            disabled={!earlier}
            onClick={() => earlier && choose(earlier.session_uid)}
          >
            ← Earlier drive
          </button>
          <button
            type="button"
            className="s"
            disabled={!later}
            onClick={() => later && choose(later.session_uid)}
          >
            Later drive →
          </button>
        </div>
      </div>
      {open ? <DriveList {...props} onChoose={choose} /> : null}
    </div>
  );
}

function DriveList({ drives, drive, filter, onFilter, onChoose, onDelete }: PickerProps) {
  // The shapes are a help to find a circuit; without them the list works the same.
  const circuits = useAnswer(ask.circuits()).data;
  const outlines = useMemo(
    () => new Map(circuits?.items.map((c): [number, Circuit["outline"]] => [c.track_id, c.outline])),
    [circuits],
  );
  // Each game has its own list of circuits, so that the two never mix.
  const circuitLists = useMemo(
    () =>
      drivesOf.gamesOf(drives).map((game) => ({
        game,
        circuits: drivesOf.circuitsOf(drivesOf.drivesOfGame(drives, game)),
      })),
    [drives],
  );
  const fastest = useMemo(() => drivesOf.fastestDrives(drives), [drives]);
  const months = useMemo(() => {
    const groups: [string, Drive[]][] = [];
    for (const d of drivesOf.filterDrives(drives, filter)) {
      const month = format.localMonth(d.started_at);
      if (groups.at(-1)?.[0] !== month) groups.push([month, []]);
      groups.at(-1)![1].push(d);
    }
    return groups;
  }, [drives, filter]);

  // Rows keep these, so choosing a filter doesn't draw every row again.
  const actions = useRef({ onChoose, onDelete });
  actions.current = { onChoose, onDelete };

  const set = (change: Partial<drivesOf.DriveFilter>) => onFilter({ ...filter, ...change });
  const filtered = JSON.stringify(filter) !== JSON.stringify(drivesOf.NO_FILTER);

  return (
    <>
      <div className="row filters">
        <Toggles
          label="Type"
          small
          options={TYPES}
          value={filter.category}
          onChange={(category) => set({ category })}
        />
        <select
          className="s"
          aria-label="Circuit"
          value={filter.trackId ?? ""}
          onChange={(e) => set({ trackId: e.target.value === "" ? null : Number(e.target.value) })}
        >
          <option value="">All circuits</option>
          {circuitLists.map(({ game, circuits }) => {
            const options = circuits.map((c) => (
              <option key={c.track_id} value={c.track_id}>
                {c.track_name}
              </option>
            ));
            return circuitLists.length > 1 ? (
              <optgroup key={game} label={format.gameName(game)}>
                {options}
              </optgroup>
            ) : (
              options
            );
          })}
        </select>
        <div className="row">
          <label className="row s">
            From
            <input type="date" value={filter.from} onChange={(e) => set({ from: e.target.value })} />
          </label>
          <label className="row s">
            To
            <input type="date" value={filter.to} onChange={(e) => set({ to: e.target.value })} />
          </label>
        </div>
        <label className="row s">
          <input
            type="checkbox"
            checked={filter.withoutFullLap}
            onChange={(e) => set({ withoutFullLap: e.target.checked })}
          />
          Show drives without a full lap
        </label>
        {filtered ? (
          <button type="button" className="s" onClick={() => onFilter(drivesOf.NO_FILTER)}>
            Clear filters
          </button>
        ) : null}
      </div>

      <div className="plist">
        {months.map(([month, list]) => (
          <section key={month}>
            <h3 className="m">{format.monthName(month)}</h3>
            {list.map((d) => (
              <Row
                key={d.session_uid}
                drive={d}
                outline={outlines.get(d.track_id)}
                chosen={d.session_uid === drive.session_uid}
                fastest={fastest.has(d.session_uid)}
                actions={actions}
              />
            ))}
          </section>
        ))}
        {months.length === 0 ? <p className="m">No drives match. Change the filters.</p> : null}
      </div>
    </>
  );
}

const Row = memo(function Row({
  drive: d,
  outline,
  chosen,
  fastest,
  actions,
}: {
  drive: Drive;
  outline: Circuit["outline"] | undefined;
  chosen: boolean;
  fastest: boolean;
  actions: { current: { onChoose: (uid: string) => void; onDelete: (drive: Drive) => void } };
}) {
  const type = format.sessionType(d.session_type_name);
  const noTime = drivesOf.hasFullLap(d) ? "no counting lap" : "no full lap";
  return (
    <div className="pw">
      <button
        type="button"
        className="prow"
        aria-pressed={chosen}
        onClick={() => actions.current.onChoose(d.session_uid)}
      >
        <span className="thumb">{outline ? <Outline points={outline} perMetre={commonScale([outline], 32, 32)} width={34} height={34} line={2.5} colour="currentColor" /> : null}</span>
        <span className="r">
          {format.dayShort(d.started_at)}, {format.clock(d.started_at)}
        </span>
        <span style={{ fontWeight: 600 }}>{d.track_name}</span>
        <span>
          {type}
          {d.car_type_name ? <span className="m s"> · {d.car_type_name}</span> : null}
        </span>
        <span>{format.plural(d.num_full_laps, "lap")}</span>
        <span className="r">{d.best_lap_ms ? format.lapTime(d.best_lap_ms) : noTime}</span>
        <span className="s">{fastest ? "Your best here" : ""}</span>
        <span className="what">
          <span className="m">
            {format.gameName(d.game)} · {format.plural(d.num_counting_laps, "counting lap")} ·{" "}
            {format.minutes(d.duration_s)} ·{" "}
            <DriveConditions drive={d} />
          </span>{" "}
          <Marks drive={d} />
        </span>
      </button>
      <button
        type="button"
        className="s"
        aria-label={`Delete ${d.track_name}, ${type}, ${format.dayLong(d.started_at)} at ${format.clock(d.started_at)}`}
        onClick={() => actions.current.onDelete(d)}
      >
        Delete
      </button>
    </div>
  );
});
