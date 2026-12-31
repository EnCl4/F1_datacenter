import assert from "node:assert/strict";
import test from "node:test";
import {
  formatAddress,
  nextAddress,
  parseAddress,
  parseLapRef,
  rememberedGame,
  rememberGame,
  type Address,
} from "../src/address.ts";

const UID = "16000000000000000001"; // larger than a number can hold exactly

const at = (hash: string): Address => parseAddress(hash);

test("the addresses of design 4.6", () => {
  const empty = { drive: null, lap: null, month: null, params: {} };
  assert.deepEqual(at(""), { ...empty, page: "home" });
  assert.deepEqual(at("#/"), { ...empty, page: "home" });
  assert.deepEqual(at(`#/drive/${UID}`), { ...empty, page: "drive", drive: UID });
  assert.deepEqual(at(`#/lap/${UID}/19?view=map&against=best&zone=4&from=2100&to=2600`), {
    page: "lap",
    drive: UID,
    lap: 19,
    month: null,
    params: { view: "map", against: "best", zone: "4", from: "2100", to: "2600" },
  });
  assert.deepEqual(at(`#/car/${UID}/3?view=tyres`).params, { view: "tyres" });
  assert.deepEqual(at(`#/race/${UID}?rival=1&show=positions`).params, {
    rival: "1",
    show: "positions",
  });
  assert.equal(at("#/month/2026-12").month, "2026-12");
});

test("parts that can't be right are left out", () => {
  assert.equal(at("#/nothing/1").page, "home");
  assert.equal(at("#/drive/abc").drive, null);
  assert.equal(at(`#/lap/${UID}`).lap, null);
  assert.equal(at(`#/lap/${UID}/0`).lap, null);
  assert.equal(at(`#/lap/${UID}/x`).lap, null);
  assert.equal(at("#/month/2026-13").month, null);
  assert.deepEqual(at(`#/car/${UID}/3?other=1`).params, {});
});

test("writing an address and reading it again", () => {
  for (const hash of [
    "#/",
    `#/drive/${UID}`,
    `#/lap/${UID}`,
    `#/lap/${UID}/19?view=zones&against=${UID}:4`,
    `#/car/${UID}/3?view=setup`,
    `#/race/${UID}?rival=1&show=gaps`,
    "#/month/2026-12",
    "#/month",
  ]) {
    assert.equal(formatAddress(at(hash)), hash);
  }
  // Home and Month hold no drive.
  assert.equal(formatAddress({ ...at("#/"), drive: UID }), "#/");
});

test("page, drive, lap and month add a history step; the rest replaces", () => {
  const lap = at(`#/lap/${UID}/19?view=map&from=2100&to=2600`);
  assert.equal(nextAddress(lap, { page: "car" }).push, true);
  assert.equal(nextAddress(lap, { drive: "5" }).push, true);
  assert.equal(nextAddress(lap, { lap: 4 }).push, true);
  assert.equal(nextAddress(at("#/month/2026-12"), { month: "2026-11" }).push, true);
  const same = nextAddress(lap, { params: { zone: 4 } });
  assert.equal(same.push, false);
  assert.equal(same.address.params.zone, "4");
});

test("another lap of the same drive keeps the selected part", () => {
  const lap = at(`#/lap/${UID}/19?view=map&from=2100&to=2600`);
  assert.deepEqual(nextAddress(lap, { lap: 4 }).address.params, {
    view: "map",
    from: "2100",
    to: "2600",
  });
});

test("another drive keeps only how things are looked at, another page nothing", () => {
  const lap = at(`#/lap/${UID}/19?view=zones&against=none&zone=4&from=1&to=90`);
  const other = nextAddress(lap, { drive: "5" }).address;
  assert.deepEqual(other, { page: "lap", drive: "5", lap: null, month: null, params: { view: "zones" } });
  const car = nextAddress(lap, { page: "car" }).address;
  assert.deepEqual(car, { page: "car", drive: UID, lap: null, month: null, params: {} });
});

test("what is given wins over what is kept, and null removes", () => {
  const lap = at(`#/lap/${UID}/19?view=map&from=2100&to=2600`);
  const next = nextAddress(lap, { params: { from: null, to: null, against: "none" } });
  assert.deepEqual(next.address.params, { view: "map", against: "none" });
  const zone = nextAddress(lap, { page: "lap", drive: "5", lap: 2, params: { view: "zones", zone: 3 } });
  assert.deepEqual(zone.address.params, { view: "zones", zone: "3" });
  assert.equal(zone.address.lap, 2);
});

test("a reference lap", () => {
  assert.deepEqual(parseLapRef(`${UID}:4`), { session_uid: UID, lap_number: 4 });
  for (const no of ["best", "none", "4", "a:4", "", undefined]) assert.equal(parseLapRef(no), null);
});

test("the live page holds its view, and no drive", () => {
  assert.equal(at("#/live").page, "live");
  assert.equal(at("#/live").drive, null);
  assert.deepEqual(at("#/live?view=drive").params, { view: "drive" });
  assert.equal(formatAddress(at("#/live?view=all")), "#/live?view=all");
  assert.equal(formatAddress({ ...at("#/live"), drive: UID }), "#/live");
  assert.equal(nextAddress(at(`#/lap/${UID}/3`), { page: "live" }).push, true);
  assert.equal(nextAddress(at("#/live?view=all"), { params: { view: "drive" } }).push, false);
});

test("the game of Home is in the address, and kept for the way back", () => {
  assert.deepEqual(at("#/?game=assetto_corsa").params, { game: "assetto_corsa" });
  rememberGame("assetto_corsa");
  assert.equal(rememberedGame(), "assetto_corsa");
});
