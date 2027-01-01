import type { ZonesResult } from "../../api";
import { number, zoneDiff } from "../../format";
import type { PageProps } from "../../App";
import { firstToWorkOn, rankZones } from "./summary";

type Go = PageProps["go"];

/** Why there is no ranking of zones, or null when there is one. */
function whyNone(zones: ZonesResult, assettoCorsa = false): string | null {
  if (!zones.full_laps) {
    return "There is no full lap in this drive, so there are no braking zones to rank.";
  }
  if (!zones.enough_laps) {
    return (
      "Too few laps. With fewer than 3 full laps there is no usual loss, " +
      "no braking variation and no best zones joined."
    );
  }
  if (!zones.defined_by || !zones.zones.length) {
    // Assetto Corsa has car models, not types of car.
    const car = assettoCorsa ? "car" : "car type";
    return `There are no braking zones for this circuit and ${car} yet, because no lap counts there.`;
  }
  return null;
}

/** The Lap page at a zone, on its typical lap (R4.4). */
const openZone = (go: Go, zone: number, lap: number | null) =>
  go({ page: "lap", lap, params: { view: "zones", zone } });

/** The zones, by the time you usually lose in each. */
export function ZoneRanking({
  zones,
  counting,
  assettoCorsa,
  go,
}: {
  zones: ZonesResult;
  /** False when the reference is only the fastest full lap. */
  counting: boolean;
  /** It has no safety car to name. */
  assettoCorsa: boolean;
  go: Go;
}) {
  const none = whyNone(zones, assettoCorsa);
  const against = counting ? "your best lap" : "your fastest full lap";
  const largest = Math.max(1, ...zones.zones.map((z) => Math.abs(z.usual_loss_ms ?? 0)));
  return (
    <section>
      <h2>Braking zones, by the time you usually lose</h2>
      {none ? (
        <p className="m">{none}</p>
      ) : (
        <>
          <p className="m s" style={{ marginBottom: 8 }}>
            {counting ? null : "No lap counts in this drive. "}
            Usual loss is the middle value of your other full laps against {against}, leaving out
            differences of 1.5 s or more. Braking varies by is the standard deviation of where you
            start braking, over your full laps without{" "}
            {assettoCorsa ? null : "safety car laps and "}laps in the pit lane. A zone can hold
            several turns.
          </p>
          <div className="crow m s" style={{ border: 0 }}>
            <span>Zone</span>
            <span>Usual loss</span>
            <span>Seconds</span>
            <span>Braking varies by</span>
          </div>
          {rankZones(zones.zones).map((z) => {
            const loss = z.usual_loss_ms;
            const spread = z.brake_spread_m === null ? "–" : `± ${number(z.brake_spread_m)} m`;
            return (
              <button
                key={z.number}
                type="button"
                className="crow r"
                onClick={() => openZone(go, z.number, z.typical_lap)}
              >
                <span className="sign">{z.number}</span>
                <span>
                  {loss === null ? null : (
                    <span
                      className={loss > 0 ? "bar" : "bar g"}
                      style={{
                        display: "block",
                        width: `${Math.max(2, (Math.abs(loss) / largest) * 100)}%`,
                      }}
                    />
                  )}
                </span>
                <span>{zoneDiff(loss, "")}</span>
                <span className="m">{spread}</span>
              </button>
            );
          })}
        </>
      )}
    </section>
  );
}

/** The one thing to work on. Nothing without a ranking. */
export function NextTime({ zones, go }: { zones: ZonesResult; go: Go }) {
  if (whyNone(zones) || zones.zones.every((z) => z.usual_loss_ms === null)) return null;
  const first = firstToWorkOn(zones.zones);
  return (
    <section className="rule">
      <h2>Next time</h2>
      {!first ? (
        <p className="m">No zone usually costs you time.</p>
      ) : (
        <>
          <p style={{ maxWidth: "52ch", margin: "6px 0 14px" }}>
            Work on zone {first.number} first. It usually costs you{" "}
            {zoneDiff(first.usual_loss_ms, "").replace("+", "")} s
            {first.brake_spread_m === null
              ? "."
              : `, and your braking point moves by about ${number(first.brake_spread_m)} m from lap to lap.`}
          </p>
          <button
            type="button"
            className="go"
            onClick={() => openZone(go, first.number, first.typical_lap)}
          >
            {first.typical_lap === null
              ? `See zone ${first.number}`
              : `See it on lap ${first.typical_lap}`}
          </button>
        </>
      )}
    </section>
  );
}
