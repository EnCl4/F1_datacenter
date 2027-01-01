import assert from "node:assert/strict";
import test from "node:test";
import {
  acLapNote,
  bestLine,
  countsWords,
  differenceLabel,
  differenceNote,
  differsLines,
  fuelNote,
  headerWords,
  lapOfRace,
  placeNote,
  referenceLine,
  sectorRows,
  tyreTitle,
} from "../src/pages/live/ac/words.ts";
import { differsShort } from "../src/pages/live/words.ts";
import { ac, type Change } from "./ac_drive.ts";

const with_ = (change: Change = {}) => ac(change);
const reference = (from: string | null, differs: string[] = []) => ({ race: { reference: { ms: 92000, from, differs } } });
const NOTHING_KNOWN = with_({
  drive: { kind: null, track: null, car: null, laps_total: null },
  fast: null, car: null, race: null, laps: [],
});

test("the header names the game, circuit, kind and car, and leaves out what isn't known", () => {
  assert.deepEqual(headerWords(with_().drive), { where: "Assetto Corsa, Test circuit, race", car: "Test car GT" });
  assert.deepEqual(headerWords(NOTHING_KNOWN.drive), { where: "Assetto Corsa", car: "" });
  assert.deepEqual(headerWords(null), { where: "Assetto Corsa", car: "" });
});

test("the label says which lap the difference is to", () => {
  const label = (change: Change) => differenceLabel(with_(change).race);
  assert.equal(label({}), "Difference to your best lap");
  assert.equal(label(reference("lap 3 on 5 December")), "Difference to lap 3 on 5 December");
  assert.equal(label(reference(null)), "Difference to the reference lap");
  assert.equal(label({ race: { reference: null } }), "Difference");
  assert.equal(differenceLabel(null), "Difference");
});

test("why there is no difference", () => {
  const note = (change: Change) => differenceNote(with_(change).fast, with_(change).race);
  assert.equal(note({}), "");
  assert.equal(note({ race: { reference: null } }), "The difference comes after the first counting lap.");
  assert.equal(note({ fast: { pit: 1 } }), "No difference in the pits");
  assert.equal(note({ race: { finished: true, reference: null } }), "The race is over");
  assert.equal(differenceNote(null, null), "");
});

test("the reference lap beside the expected time, with its lap and what differs", () => {
  assert.equal(bestLine(with_().race), "Best 1:32.000, lap 2");
  assert.equal(bestLine(with_(reference("lap 3 on 5 December")).race), "Best 1:32.000, lap 3 on 5 December");
  assert.equal(bestLine(with_(reference(null)).race), "Best 1:32.000");
  assert.equal(bestLine(with_({ race: { reference: null } }).race), "No reference lap yet");
  assert.equal(bestLine(with_({ race: { finished: true } }).race), "The race is over");
  assert.equal(referenceLine(with_().race), "Reference: lap 2 of this drive, 1:32.000");
  assert.equal(referenceLine(with_({ race: { reference: null } }).race), "No reference lap yet");
  assert.equal(referenceLine(with_({ race: { reference: { ms: null, from: null } } }).race), "Reference lap not known");
  assert.equal(referenceLine(with_({ race: { finished: true } }).race), "");
  assert.equal(referenceLine(null), "");
  assert.deepEqual(differsLines(["tyre age: 1 lap, now 3 laps"]), ["Tyre age: 1 lap, now 3 laps"]);
  assert.deepEqual(differsLines([]), ["Nothing differs in its conditions"]);
  assert.deepEqual(differsLines(null), []);
  assert.deepEqual(differsLines(["a: 1", "b: 2", "c: 3", "d: 4", "e: 5"]), ["A: 1", "B: 2", "C: 3", "And 2 more: d, e"]);
  assert.equal(differsShort(["tyre age: 1 lap, now 3 laps", "grip: 98 %, now 99 %"]), "Differs: tyre age, grip");
});

test("the lap, and whether it counts or why not", () => {
  assert.equal(lapOfRace(with_().drive, 4), "4 / 8");
  assert.equal(lapOfRace(with_({ drive: { kind: "practice" } }).drive, 4), "4");
  assert.equal(lapOfRace(with_({ drive: { laps_total: null } }).drive, 4), "4");
  assert.equal(lapOfRace(with_().drive, null), "–");
  const counts = (fast: object) => countsWords(with_({ fast }).fast);
  assert.equal(counts({}), "This lap counts");
  assert.equal(counts({ counts: false, why_not: "first_lap" }), "Doesn't count: first lap");
  assert.equal(counts({ counts: false, why_not: "off_track" }), "Doesn't count: off the track");
  assert.equal(counts({ counts: false, why_not: "pit" }), "Doesn't count: through the pits");
  assert.equal(counts({ counts: false, why_not: "incomplete" }), "Doesn't count: not recorded in full");
  assert.equal(counts({ counts: false, why_not: null }), "This lap doesn't count");
  assert.equal(counts({ counts: null }), "");
  assert.equal(countsWords(null), "");
});

test("the place, with the words at the line", () => {
  const note = (change: Change) => placeNote(with_(change).drive, with_(change).race);
  assert.equal(note({}), "At the line, up 4 from the start");
  assert.equal(note({ race: { place: 9 } }), "At the line, down 2 from the start");
  assert.equal(note({ race: { place: 7 } }), "At the line, as at the start");
  assert.equal(note({ race: { start_place: null } }), "At the line");
  assert.equal(note({ race: { place: null } }), "At the line");
  assert.equal(note({ race: { finished: true } }), "At the finish, up 4 from the start");
  assert.equal(note({ race: { place_at: "live" } }), "Up 4 from the start");
  assert.equal(note({ drive: { kind: "practice" } }), "Places in races only");
  assert.equal(note({ drive: { kind: "qualifying" } }), "Places in races only");
  assert.equal(note({ drive: { kind: null } }), "");
  assert.equal(note({ race: null }), "");
});

test("fuel: the forecast, switched off, and before a full lap", () => {
  const note = (change: Change) => fuelNote(with_(change).car, with_(change).race);
  assert.equal(note({}), "Forecast: 2.1 laps to spare");
  assert.equal(note({ car: { fuel_spare: -0.6 } }), "Forecast: 0.6 laps missing");
  assert.equal(note({ car: { fuel_spare: 0.02 } }), "Forecast: just enough");
  assert.equal(note({ car: { fuel_spare: null } }), "");
  assert.equal(note({ car: { fuel_off: true, fuel_laps: null, fuel_spare: null } }), "Fuel use is switched off");
  assert.equal(note({ car: { fuel_laps: null, fuel_spare: null } }), "After a full lap");
  assert.equal(note({ race: { finished: true } }), "The race is over");
  assert.equal(note({ car: null }), "");
});

test("sectors against the reference lap, also of an earlier drive; any number of them", () => {
  const rows = (change: Change) => {
    const state = with_(change);
    return sectorRows(state.fast, state.race);
  };
  const own = rows({ fast: { sector: 2, sectors: [30000, 31100, null] } });
  assert.equal(own.ref, "Lap 2");
  assert.deepEqual(own.rows.map((r) => [r.n, r.ms, r.ref_ms, r.diff_ms, r.now]), [
    [1, 30000, 30100, -100, false], [2, 31100, 31000, 100, false], [3, null, 30900, null, true],
  ]);
  const earlier = rows({ race: { reference: { ms: 92000, from: "lap 2 on 5 December", sectors: [30000, 31000, 31000], differs: [] } } });
  assert.equal(earlier.ref, "Reference");
  assert.deepEqual(earlier.rows.map((r) => r.diff_ms), [120, null, null]);
  const unknown = rows(reference("lap 2 on 5 December"));
  assert.equal(unknown.ref, null);
  assert.deepEqual(unknown.rows.map((r) => r.ref_ms), [null, null, null]);
  assert.equal(rows({ race: { reference: null } }).ref, null);
  assert.equal(rows({ fast: { sectors: [1, null] } }).rows.length, 2);
  const five = rows({ fast: { sectors: [1, 2, 3, null, null] } });
  assert.deepEqual([five.rows.length, five.rows[4].ref_ms], [5, null]);
  assert.deepEqual(rows({ fast: { sectors: null } }).rows, []);
  assert.deepEqual(rows({ fast: null }).rows, []);
});

test("tyres and the notes of laps", () => {
  assert.equal(tyreTitle(with_().car), "Tyres, Slick Medium (M), 3 laps");
  assert.equal(tyreTitle(with_({ car: { tyre_age: 1 } }).car), "Tyres, Slick Medium (M), 1 lap");
  assert.equal(tyreTitle(with_({ car: { tyre: null, tyre_age: null } }).car), "Tyres");
  assert.equal(tyreTitle(null), "Tyres");
  const lap = (over: object) => with_({ laps: [{ lap: 1, ms: 90000, counts: true, ...over }] }).laps![0];
  assert.equal(acLapNote(lap({}), true), "best");
  assert.equal(acLapNote(lap({}), false), "");
  assert.equal(acLapNote(lap({ counts: false, why_not: "off_track" }), false), "off the track");
  assert.equal(acLapNote(lap({ counts: false }), false), "doesn't count");
  assert.equal(acLapNote(lap({ counts: false, why_not: "pit", stop_s: 28.7 }), false), "through the pits, stop 28.7 s");
});
