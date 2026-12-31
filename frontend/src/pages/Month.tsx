import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ask, useAnswer, type Circuit, type DeletedDrive, type Drive } from "../api";
import { commonScale } from "../draw/geometry";
import { Outline } from "../draw/Map";
import {
  drivesOfMonth,
  hasFullLap,
  monthsWithDrives,
  monthTotals,
  newBests,
  notesLeft,
} from "../drives";
import * as format from "../format";
import type { PageProps } from "../App";
import { Head, Stat } from "../parts/Head";
import { calendarCells, dayKey, entriesOfDay, monthsAround } from "./month/calendar";
import { DayBox, NoteBox, NoteButton } from "./month/Notes";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** The opened button of a day: several drives at one circuit, or notes of deleted ones. */
interface Choice {
  day: string;
  trackId: number;
  gone: boolean;
}

const lapsOf = (drives: readonly Drive[]) =>
  format.plural(
    drives.reduce((sum, d) => sum + d.num_full_laps, 0),
    "lap",
  );

export function Month({
  drive,
  drives: all,
  address,
  go,
  whenEmpty,
}: Omit<PageProps, "drive"> & {
  /** `null` in a library without drives: there can still be notes. */
  drive: Drive | null;
  /** Shown when there is no drive and no note either. */
  whenEmpty?: ReactNode;
}) {
  // Hidden here too, as in the list of drives (R2.4).
  const drives = useMemo(() => all.filter(hasFullLap), [all]);
  const answer = useAnswer(ask.deletedDrives());
  // A removed note leaves at once, without waiting for the notes to be read again.
  const [removed, setRemoved] = useState<ReadonlySet<string>>(new Set<string>());
  const notes = useMemo(
    () => notesLeft(answer.data?.items ?? [], all).filter((n) => !removed.has(n.session_uid)),
    [answer.data, all, removed],
  );
  const months = monthsWithDrives(drives, notes);
  // Without a drive: the newest month with a note, which stays when that note is removed.
  const newest = useRef<string>();
  if (!drive && answer.data) newest.current ??= months.at(-1);
  const month =
    address.month ??
    (drive ? format.localMonth(drive.started_at) : newest.current) ??
    format.localMonth(new Date().toISOString());
  const circuits = useAnswer(ask.circuits());
  const outlines = useMemo(
    () => new Map(circuits.data?.items.map((c) => [c.track_id, c])),
    [circuits.data],
  );
  const [choice, setChoice] = useState<Choice | null>(null);

  // Where the focus goes once a removed note has left the page.
  const refocus = useRef<{ row: number; button: number } | null>(null);
  const noteRemoved = (note: DeletedDrive) => {
    const rows = [...document.querySelectorAll<HTMLElement>("[data-remove]")];
    const buttons = [...document.querySelectorAll(".cal button")];
    refocus.current = {
      row: rows.findIndex((row) => row.dataset.remove === note.session_uid),
      button: buttons.findIndex((b) => b.getAttribute("aria-expanded") === "true"),
    };
    setRemoved((before) => new Set(before).add(note.session_uid));
  };
  // The next row of the box; else the button in that place of the calendar; else the title.
  useEffect(() => {
    const at = refocus.current;
    if (!at) return;
    refocus.current = null;
    const rows = document.querySelectorAll<HTMLElement>("[data-remove]");
    if (rows.length) return rows[Math.min(at.row, rows.length - 1)].focus();
    const buttons = document.querySelectorAll<HTMLElement>(".cal button");
    if (buttons.length) return buttons[Math.min(at.button, buttons.length - 1)].focus();
    const title = document.querySelector<HTMLElement>("main h1");
    if (title) title.tabIndex = -1;
    title?.focus();
  }, [removed]);

  if (!answer.data && !answer.error) {
    return (
      <p className="m" role="status">
        Loading…
      </p>
    );
  }
  if (!drive && !months.length && !address.month && !removed.size && !answer.error) {
    return <>{whenEmpty}</>;
  }

  const bests = newBests(drives, month);
  const better = drives.filter((d) => bests.has(d.session_uid)).reverse();
  const totals = monthTotals(drives, month, notes);
  const { earlier, later } = monthsAround(months, month);
  const monthDrives = drivesOfMonth(drives, month);
  const monthNotes = drivesOfMonth(notes, month);
  const entries = (day: string) => entriesOfDay(monthDrives, monthNotes, day);
  const days = format.plural(totals.days, "day");

  const show = (to: string) => {
    setChoice(null);
    go({ month: to });
  };
  const open = (d: Drive) => go({ page: "drive", drive: d.session_uid });
  const chosen = choice?.day.startsWith(month)
    ? (entries(choice.day).find(
        (e) => e.gone === choice.gone && e.list[0].track_id === choice.trackId,
      ) ?? null)
    : null;
  const closeBox = () => setChoice(null);
  const boxKey = choice && `${choice.day} ${choice.trackId} ${choice.gone}`;

  return (
    <>
      <Head
        title={
          !totals.drives
            ? "No driving in this month."
            : better.length
              ? `${format.plural(better.length, "new best lap")} in ${days} of driving.`
              : `${days} of driving.`
        }
        sub={format.monthName(month)}
      >
        <button type="button" disabled={!earlier} onClick={() => show(earlier!)}>
          ← Earlier month
        </button>
        <button type="button" disabled={!later} onClick={() => show(later!)}>
          Later month →
        </button>
      </Head>

      {answer.error ? (
        <p className="error" role="alert">
          {answer.error.message}
        </p>
      ) : null}

      {totals.drives ? (
        <div className="stats totals">
          <Stat label="Driving" value={format.minutes(totals.seconds)} />
          <Stat label="Drives" value={format.number(totals.drives)} />
          <Stat label="Full laps" value={format.number(totals.laps)} />
          <Stat label="Circuits" value={format.number(totals.circuits)} />
        </div>
      ) : null}

      <div className="cal">
        {WEEKDAYS.map((name) => (
          <div key={name} className="hd">
            {name}
          </div>
        ))}
        {calendarCells(month).map((day, i) => {
          if (day === null) return <div key={i} />;
          const key = dayKey(month, day);
          const list = entries(key);
          return (
            <div key={i} className={list.length ? "on" : undefined}>
              <span className={list.length ? "r" : "m"}>{day}</span>
              {list.map((entry) => {
                const [first] = entry.list;
                const on =
                  choice?.day === key &&
                  choice.trackId === first.track_id &&
                  choice.gone === entry.gone;
                const toggle = () =>
                  setChoice(on ? null : { day: key, trackId: first.track_id, gone: entry.gone });
                if (entry.gone) {
                  return (
                    <NoteButton
                      key={`deleted ${first.track_id}`}
                      notes={entry.list}
                      thumb={<Thumb circuit={outlines.get(first.track_id)} colour="var(--mut)" />}
                      open={on}
                      onClick={toggle}
                    />
                  );
                }
                const here = entry.list;
                const several = here.length > 1;
                const isNew = here.some((d) => bests.has(d.session_uid));
                return (
                  <button
                    key={first.track_id}
                    type="button"
                    className="dayb daydrive"
                    aria-expanded={several ? on : undefined}
                    onClick={() => (several ? toggle() : open(entry.list[0]))}
                  >
                    <Thumb circuit={outlines.get(first.track_id)} />
                    <span>
                      {first.track_name}
                      <span className="m">{format.gameName(first.game)}</span>
                      <span className="m">
                        {lapsOf(here)}
                        {several ? `, ${here.length} drives` : ""}
                      </span>
                      {isNew ? <b className="newbest">new best</b> : null}
                    </span>
                  </button>
                );
              })}
            </div>
          );
        })}
      </div>

      {chosen && !chosen.gone ? (
        <DayBox
          key={boxKey}
          title={`${chosen.list[0].track_name}, ${format.dayMonth(
            chosen.list[0].started_at,
          )}: choose a drive`}
          onClose={closeBox}
        >
          <DriveTable drives={chosen.list} bests={bests} onOpen={open} />
        </DayBox>
      ) : null}
      {chosen?.gone ? (
        <NoteBox key={boxKey} notes={chosen.list} onClose={closeBox} onRemoved={noteRemoved} />
      ) : null}

      {better.length ? (
        <section className="rule">
          <h2>New best laps</h2>
          <p className="m s">
            Faster than every earlier drive at the same circuit, with the same type and{" "}
            {better.some((d) => format.isAssettoCorsa(d.game)) ? "car" : "car type"}.
          </p>
          <DriveTable drives={better} bests={bests} onOpen={open} circuit />
        </section>
      ) : null}
    </>
  );
}

function Thumb({
  circuit,
  colour = "var(--ink)",
}: {
  circuit: Circuit | undefined;
  colour?: string;
}) {
  if (!circuit) return null;
  return (
    <span className="thumb">
      <Outline
        points={circuit.outline}
        perMetre={commonScale([circuit.outline], 30, 30)}
        width={34}
        height={34}
        line={2.5}
        colour={colour}
      />
    </span>
  );
}

function DriveTable({
  drives,
  bests,
  onOpen,
  circuit,
}: {
  drives: Drive[];
  bests: ReadonlySet<string>;
  onOpen: (d: Drive) => void;
  /** Show the circuit and the date, when the rows aren't all of one. */
  circuit?: boolean;
}) {
  return (
    <table className="tight">
      <thead>
        <tr>
          {circuit ? <th>Circuit</th> : null}
          <th>{circuit ? "Date" : "Start"}</th>
          <th>Game</th>
          <th>Type</th>
          <th>{drives.some((d) => format.isAssettoCorsa(d.game)) ? "Car" : "Car type"}</th>
          <th className="n">Full laps</th>
          <th className="n">Best lap</th>
          <th>
            <span className="unseen">Open</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {drives.map((d) => (
          <tr key={d.session_uid}>
            {circuit ? <td>{d.track_name}</td> : null}
            <td>{circuit ? format.dayShort(d.started_at) : format.clock(d.started_at)}</td>
            <td>{format.gameName(d.game)}</td>
            <td>{format.sessionType(d.session_type_name)}</td>
            <td>{d.car_type_name}</td>
            <td className="n">{format.number(d.num_full_laps)}</td>
            <td className="n">
              {format.lapTime(d.best_lap_ms)}
              {!circuit && bests.has(d.session_uid) ? <b> new best</b> : null}
            </td>
            <td className="n">
              <button
                type="button"
                className="s"
                aria-label={`Open the drive at ${d.track_name}, ${format.dayShort(
                  d.started_at,
                )} ${format.clock(d.started_at)}`}
                onClick={() => onOpen(d)}
              >
                Open
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
