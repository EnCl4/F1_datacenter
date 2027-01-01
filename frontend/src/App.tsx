/**
 * The shell of the new pages: header, navigation, recording status, processing lines,
 * the choice of a drive and the window that deletes one. In the last step it becomes
 * `App.tsx`.
 *
 * THE CONTRACT BETWEEN THE SHELL AND THE PAGES
 *
 * Each page is one component in `pages/`, named like its file, that takes `PageProps`:
 *
 *   drive      The chosen drive (its row from the list). Never missing: without any
 *              drive, the shell shows a sentence instead of the page.
 *   drives     All drives, newest first. Work things out from it with `drives.ts`.
 *   address    What the address says: page, drive, lap, month and params (after "?").
 *              `lap` is null when none is named: the page shows its default lap.
 *              `month` is null when none is named: Month shows its default month.
 *   go(to)     Go to a page, drive, lap or month: `go({ page: "lap", lap: 4,
 *              params: { view: "zones", zone: 3 } })`. See `address.ts` for what stays.
 *   setParams  Change what is after "?", without a step in the history:
 *              `setParams({ from: 2100, to: 2600 })`; `null` removes one.
 *   askDelete  Open the window that deletes a drive: `askDelete(drive)`.
 *
 * Live is the exception: it is about what is driven now, so it takes only `view` and needs no
 * drive. Its choice of view stands in the header, and it shows the state of the recorder
 * itself.
 *
 * What the shell does, so the pages don't:
 * - It draws the choice of a drive above After the drive, Lap, Car and Race.
 * - On Home, it says which drives are saved but can't be shown yet (feature 012, 5.5).
 * - On those four, a page starts again (new `key`) when another drive is chosen.
 * - It replaces the address of a drive that doesn't exist.
 * - A page reads its data with `useAnswer(ask.…)` from `api.ts` and draws it with
 *   `<Shown>`, which also shows the server's text when there is an error. It doesn't
 *   watch `library_revision`: the answers are read again by themselves.
 * - Numbers and dates are written with `format.ts` only.
 *
 * Shared parts, in `parts/`:
 *   Head({ title, sub?, children? })        the top of a page, buttons as children
 *   Stat({ label, value, note? })           a big number; several go in `.stats`   (Head.tsx)
 *   Toggles({ label, options, value, onChange, small? })    pressed buttons    (Toggles.tsx)
 *   Switch({ checked, disabled?, onChange, children })                         (Toggles.tsx)
 *   Shown({ answer, children: data => … })  loading, the server's error, or the data
 *   Conditions({ context })                 what differs in a comparison   (Conditions.tsx)
 *   DriveConditions({ drive })              weather, temperatures, AI, assists
 *   Marks({ drive, parts? })                started late, ended early, data lost, kept
 * `theme.css` holds the prototype's layout classes (head, row, two, half, rule, tight,
 * crow, wall, cal, rc, srow, stage, tyres, …) and colour variables.
 */
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type MouseEvent,
  type ReactElement,
} from "react";
import {
  formatAddress,
  go,
  nextAddress,
  rememberDrive,
  rememberedDrive,
  replaceAddress,
  showsDrive,
  useAddress,
  type Address,
  type Page,
  type ParamChanges,
  type Target,
} from "./address";
import {
  ask,
  forgetAnswers,
  getStatus,
  useAnswer,
  type Drive,
  type RecorderState,
} from "./api";
import { chosenDrive, NO_FILTER } from "./drives";
import { dayMonth, localMonth, waitingLine } from "./format";
import { AfterDrive } from "./pages/AfterDrive";
import { Car } from "./pages/Car";
import { Home } from "./pages/Home";
import { Lap } from "./pages/Lap";
import { Live, type LiveView } from "./pages/Live";
import { Month } from "./pages/Month";
import { Race } from "./pages/Race";
import { DeleteDrive } from "./parts/DeleteDrive";
import { DrivePicker } from "./parts/DrivePicker";
import { Logo } from "./parts/Logo";
import { ProcessingLine } from "./parts/ProcessingLine";
import { RecordingStatus } from "./parts/RecordingStatus";
import { Toggles } from "./parts/Toggles";
import { useTheme } from "./theme";

export interface PageProps {
  drive: Drive;
  drives: readonly Drive[];
  address: Address;
  go: (to: Target) => void;
  setParams: (changes: ParamChanges) => void;
  askDelete: (drive: Drive) => void;
}

const PAGES: readonly [Page, string, (props: PageProps) => ReactElement][] = [
  ["home", "Home", Home],
  ["drive", "After the drive", AfterDrive],
  ["lap", "Lap", Lap],
  ["car", "Car", Car],
  ["race", "Race", Race],
  ["month", "Month", Month],
];

/** The links, in their order: Live, which is no page of a drive, is the last. */
const LINKS: readonly (readonly [Page, string])[] = [
  ...PAGES.map(([name, text]) => [name, text] as const),
  ["live", "Live"],
];
const VIEWS: readonly (readonly [LiveView, string])[] = [
  ["all", "Everything"],
  ["drive", "While driving"],
];

/** The pages that are about one drive. */
const ONE_DRIVE: readonly Page[] = ["drive", "lap", "car", "race"];

const setParams = (params: ParamChanges) => go({ params });

/** The recorder and the processing, asked every 5 s, or every 2 s while processing. */
function useStatus() {
  const [state, setState] = useState<{
    status: RecorderState | null;
    /** False until the first answer or failure. The list waits for it, so that a drive
        finished after the list was read always shows up as a new revision. */
    ready: boolean;
    reachable: boolean;
  }>({ status: null, ready: false, reachable: true });
  const revision = useRef<number>();
  const recorder = useRef<string>();
  const failed = useRef(false);
  const every = state.status?.processing?.running ? 2000 : 5000;

  useEffect(() => {
    let cancelled = false;
    let sent = 0;
    let answered = 0;
    const poll = () => {
      const n = ++sent;
      // An answer that arrives after a newer one is dropped.
      const late = () => {
        if (cancelled || n < answered) return true;
        answered = n;
        return false;
      };
      getStatus().then(
        (status) => {
          if (late()) return;
          const next = status.processing?.library_revision;
          const changed =
            next !== undefined && revision.current !== undefined && next !== revision.current;
          revision.current = next ?? revision.current;
          // A recorder window that closes may have deleted drives, which leaves notes.
          const over =
            recorder.current !== undefined &&
            recorder.current !== "stopped" &&
            status.state === "stopped";
          recorder.current = status.state;
          // Also read again when the library is back: it may have been started anew.
          if (changed || over || failed.current) forgetAnswers();
          failed.current = false;
          setState({ status, ready: true, reachable: true });
        },
        () => {
          if (late()) return;
          failed.current = true;
          setState({ status: null, ready: true, reachable: false });
        },
      );
    };
    poll();
    const timer = setInterval(poll, every);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [every]);

  return state;
}

/** The address with another drive: its lap and what was chosen inside it go. */
const onDrive = (address: Address, uid: string): Address =>
  nextAddress(address, { drive: uid }).address;

export function App() {
  const address = useAddress();
  const { status, ready, reachable } = useStatus();
  const [theme, changeTheme] = useTheme();
  const list = useAnswer(ready ? ask.drives() : null);
  // A deleted drive leaves at once, without waiting for the list to be read again (R12.3).
  const [deleted, setDeleted] = useState<ReadonlySet<string>>(new Set<string>());
  const drives = useMemo(
    () => list.data?.items.filter((d) => !deleted.has(d.session_uid)) ?? null,
    [list.data, deleted],
  );
  const drive = drives ? chosenDrive(drives, address.drive ?? rememberedDrive()) : null;
  const unknown =
    address.drive !== null && !!drives && !drives.some((d) => d.session_uid === address.drive);

  const [pickerOpen, setPickerOpen] = useState(false);
  const [filter, setFilter] = useState(NO_FILTER);
  const [deleting, setDeleting] = useState<Drive | null>(null);
  const [told, setTold] = useState<string | null>(null);

  // An address of a drive that doesn't exist shows the newest drive with a full lap.
  // Not while the list is being read: the drive may be the one that is new.
  useEffect(() => {
    if (!drive || list.loading) return;
    if (unknown) replaceAddress(onDrive(address, drive.session_uid));
    // Chosen only when the address says so, or did before.
    else if (address.drive) rememberDrive(address.drive);
    else showsDrive(drive.session_uid);
  }, [address, drive, unknown, list.loading]);

  useEffect(() => {
    if (!told) return;
    const timer = setTimeout(() => setTold(null), 7000);
    return () => clearTimeout(timer);
  }, [told]);

  const gone = useCallback(
    (old: Drive, complete: boolean) => {
      if (complete) setTold(`${old.track_name}, ${dayMonth(old.started_at)}, was deleted.`);
      setDeleted((before) => new Set(before).add(old.session_uid));
      // If it was the chosen drive, the newest one that is left takes its place.
      if (old.session_uid !== drive?.session_uid) return;
      const left = (drives ?? []).filter((d) => d.session_uid !== old.session_uid);
      const next = chosenDrive(left, null);
      if (!next) return;
      replaceAddress(onDrive({ ...address, drive: old.session_uid }, next.session_uid));
      rememberDrive(next.session_uid);
    },
    [address, drive, drives],
  );

  const closeDelete = () => {
    setDeleting(null);
    // The button that opened the window may have left with its drive.
    if (document.activeElement === document.body) {
      document.querySelector<HTMLElement>(".sesb")?.focus();
    }
  };

  const follow = (event: MouseEvent, to: Target) => {
    // A click that asks for a new tab is left to the browser.
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    go(to);
  };

  const processing = status?.processing;
  const live = address.page === "live";
  const view: LiveView = address.params.view === "drive" ? "drive" : "all";

  const waiting = waitingLine(status?.waiting ?? []);
  const waits = waiting ? <p className="m waiting">{waiting}</p> : null;

  let page: ReactElement | null;
  if (live) {
    page = <Live view={view} />;
  } else if (!drives) {
    page = list.error ? (
      <p className="error" role="alert">
        {list.error.message}
      </p>
    ) : (
      <p className="m" role="status">
        Loading…
      </p>
    );
  } else if (!drive) {
    // With drives that wait, something was recorded.
    const none =
      waits ??
      (processing?.running ? null : (
        <p className="m">No sessions recorded yet. Start the recorder, then drive.</p>
      ));
    // The notes of deleted drives stay in their months (feature 009).
    page =
      address.page === "month" ? (
        <Month
          drive={null}
          drives={drives}
          address={address}
          go={go}
          setParams={setParams}
          askDelete={setDeleting}
          whenEmpty={none}
        />
      ) : (
        none
      );
  } else if (unknown && list.loading) {
    page = (
      <p className="m" role="status">
        Loading…
      </p>
    );
  } else {
    const [, , Shows] = PAGES.find(([p]) => p === address.page)!;
    const oneDrive = ONE_DRIVE.includes(address.page);
    page = (
      <>
        {address.page === "home" ? waits : null}
        {oneDrive ? (
          <DrivePicker
            drives={drives}
            drive={drive}
            open={pickerOpen}
            onOpen={setPickerOpen}
            filter={filter}
            onFilter={setFilter}
            onChoose={(uid) => go({ drive: uid })}
            onDelete={setDeleting}
          />
        ) : null}
        <Shows
          key={oneDrive ? `${address.page} ${drive.session_uid}` : address.page}
          drive={drive}
          drives={drives}
          address={address}
          go={go}
          setParams={setParams}
          askDelete={setDeleting}
        />
      </>
    );
  }

  return (
    <>
      <header className={live ? "onlive" : undefined}>
        <Logo />
        <nav aria-label="Pages">
          {LINKS.map(([name, text]) => {
            // Month opens on the month of the chosen drive.
            const to: Target =
              name === "month" && address.page !== "month" && drive
                ? { page: name, month: localMonth(drive.started_at) }
                : { page: name };
            const from = { ...address, drive: drive?.session_uid ?? null };
            return (
              <a
                key={name}
                href={formatAddress(nextAddress(from, to).address)}
                aria-current={name === address.page ? "page" : undefined}
                onClick={(event) => follow(event, to)}
              >
                {text}
              </a>
            );
          })}
        </nav>
        {/* The live page writes here what is driven, when the game says it (feature 013). */}
        {live ? <div className="liveof" id="live-of" /> : null}
        <div className="right">
          {live ? (
            <Toggles label="View" options={VIEWS} value={view} onChange={(v) => setParams({ view: v })} small />
          ) : (
            <RecordingStatus status={status} />
          )}
          <button type="button" onClick={changeTheme}>
            {theme === "dark" ? "Light mode" : "Dark mode"}
          </button>
        </div>
      </header>

      {/* The live page says itself what it lacks, and a line more would move its values. */}
      {live ? null : <ProcessingLine processing={processing} reachable={reachable} />}

      <main className={live ? "onlive" : undefined}>{page}</main>

      {deleting ? (
        <DeleteDrive drive={deleting} onGone={gone} onClose={closeDelete} />
      ) : null}
      {told ? (
        <div className="told" role="status">
          {told}
        </div>
      ) : null}
    </>
  );
}
