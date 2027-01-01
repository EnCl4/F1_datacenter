import assert from "node:assert/strict";
import test from "node:test";
import * as format from "../src/format.ts";

test("lap times", () => {
  assert.equal(format.lapTime(82758), "1:22.758");
  assert.equal(format.lapTime(60000), "1:00.000");
  assert.equal(format.lapTime(59123), "0:59.123");
  assert.equal(format.lapTime(603005), "10:03.005");
  for (const none of [null, undefined, 0, -1, Number.NaN]) assert.equal(format.lapTime(none), "–");
});

test("sector times and plain seconds", () => {
  assert.equal(format.sectorTime(28123), "28.123");
  assert.equal(format.sectorTime(null), "–");
  assert.equal(format.seconds(320), "0.32");
  assert.equal(format.seconds(-1234, 3), "1.234");
  assert.equal(format.seconds(undefined), "–");
});

test("signed seconds use a real minus, and ± for zero", () => {
  assert.equal(format.signedSeconds(1234), "+1.234");
  assert.equal(format.signedSeconds(-1234), "−1.234");
  assert.equal(format.signedSeconds(0), "±0.000");
  assert.equal(format.signedSeconds(-0.4), "±0.000");
  assert.equal(format.signedSeconds(4, 2), "±0.00");
  assert.equal(format.signedSeconds(-6, 2), "−0.01");
  assert.equal(format.signedSeconds(null), "–");
});

test("signed numbers", () => {
  assert.equal(format.signed(6), "+6");
  assert.equal(format.signed(-6), "−6");
  assert.equal(format.signed(0.2), "±0");
  assert.equal(format.signed(-1.25, 1), "−1.3");
  assert.equal(format.signed(null), "–");
});

test("a zone difference below 30 ms is equal", () => {
  assert.equal(format.zoneDiff(29), "equal");
  assert.equal(format.zoneDiff(-29), "equal");
  assert.equal(format.zoneDiff(0), "equal");
  assert.equal(format.zoneDiff(30), "+0.03 s");
  assert.equal(format.zoneDiff(-30), "−0.03 s");
  assert.equal(format.zoneDiff(340), "+0.34 s");
  assert.equal(format.zoneDiff(340, ""), "+0.34");
  assert.equal(format.zoneDiff(null), "–");
});

test("numbers and units", () => {
  assert.equal(format.number(12.34, 1), "12.3");
  assert.equal(format.number(-2), "−2");
  assert.equal(format.number(-0.2), "0");
  assert.equal(format.number(null), "–");
  assert.equal(format.percent(1.46), "1.5%");
  assert.equal(format.kg(12.34), "12.3 kg");
  assert.equal(format.celsius(31), "31°C");
  assert.equal(format.metres(2104.4), "2104 m");
  assert.equal(format.kg(null), "–");
  assert.equal(format.celsius(undefined), "–");
  assert.equal(format.metres(null), "–");
});

test("lengths of a drive", () => {
  assert.equal(format.minutes(12), "less than 1 min");
  assert.equal(format.minutes(2151), "36 min");
  assert.equal(format.minutes(5959), "1 h 39 min");
  assert.equal(format.minutes(3600), "1 h 0 min");
  assert.equal(format.minutes(null), "–");
});

test("dates in the en-GB style, in the time of this computer", () => {
  // No "Z": the text is read as local time, so the test works in every time zone.
  const iso = "2026-12-09T08:05:00";
  assert.equal(format.dayShort(iso), "9 Dec");
  assert.equal(format.dayMonth(iso), "9 December");
  assert.equal(format.dayLong(iso), "9 December 2026");
  assert.equal(format.clock(iso), "08:05");
  assert.equal(format.localDay(iso), "2026-12-09");
  assert.equal(format.localMonth(iso), "2026-12");
  assert.equal(format.monthName("2026-12"), "December 2026");
  assert.equal(format.dayShort(""), "–");
  assert.equal(format.dayLong("nonsense"), "–");
  assert.equal(format.localDay(""), "");
});

test("ordinals", () => {
  const wanted: [number, string][] = [
    [1, "1st"], [2, "2nd"], [3, "3rd"], [4, "4th"], [11, "11th"], [12, "12th"],
    [13, "13th"], [21, "21st"], [22, "22nd"], [23, "23rd"], [111, "111th"], [101, "101st"],
  ];
  for (const [n, text] of wanted) assert.equal(format.ordinal(n), text);
  assert.equal(format.ordinal(null), "–");
});

test("counted words", () => {
  assert.equal(format.plural(1, "lap"), "1 lap");
  assert.equal(format.plural(0, "lap"), "0 laps");
  assert.equal(format.plural(2, "drive"), "2 drives");
});

test("session types and reasons in plain words", () => {
  assert.equal(format.sessionType("Time Trial"), "Time trial");
  assert.equal(format.sessionType("OSQ"), "One-shot qualifying");
  assert.equal(format.sessionType("Race"), "Race");
  assert.equal(format.exclusion("first_lap"), "First lap");
  assert.equal(format.exclusion("something_new"), "something_new");
  assert.equal(format.exclusion(null), "");
});

test("the game, its fuel and why a lap doesn't count", () => {
  assert.equal(format.gameName("assetto_corsa"), "Assetto Corsa");
  assert.equal(format.gameName("f1_23"), "F1 23");
  assert.equal(format.gameName(undefined), "F1 23");
  assert.equal(format.fuel(2.7358, "assetto_corsa", 2), "2.74 L");
  assert.equal(format.fuel(2.7358, "f1_23", 2), "2.74 kg");
  assert.equal(format.fuelUnit("assetto_corsa"), "L");
  assert.equal(format.exclusion("off_track"), "Off track");
  assert.equal(format.exclusion("pit", 2337), "Pit lap, off track");
  assert.equal(format.exclusion("pit", 0), "Pit lap");
  assert.equal(format.exclusion("off_track", 2337), "Off track");
});

test("the line about drives that wait", () => {
  const ac = (session_type_name: string, drives: number) => ({ game: "assetto_corsa", session_type_name, drives });
  assert.equal(format.waitingLine([]), "");
  assert.equal(
    format.waitingLine([ac("Race", 1)]),
    "1 Assetto Corsa race is saved. This version can't show it yet.",
  );
  assert.equal(
    format.waitingLine([ac("Race", 2)]),
    "2 Assetto Corsa races are saved. This version can't show them yet.",
  );
  assert.equal(
    format.waitingLine([ac("Hotlap", 2), ac("Qualifying", 1), ac("Unknown", 1)]),
    "2 Assetto Corsa hotlap sessions, 1 qualifying session and 1 drive of an unknown type are saved. " +
      "This version can't show them yet.",
  );
  assert.equal(
    format.waitingLine([ac("Time attack", 1), ac("Drift", 3)]),
    "1 Assetto Corsa time attack session and 3 drift sessions are saved. This version can't show them yet.",
  );
});
