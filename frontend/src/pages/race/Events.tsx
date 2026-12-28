import { useState } from "react";
import type { RaceResult } from "../../calls";
import { Toggles } from "../../parts/Toggles";
import { shownEvents, type EventFilter } from "./words";

const KINDS: [EventFilter, string][] = [
  ["all", "All events"],
  ["overtake", "Overtakes"],
  ["penalty", "Penalties and warnings"],
  ["fastest", "Fastest laps"],
  ["end", "Retirements and winner"],
];

export function Events({ race }: { race: RaceResult }) {
  const [who, setWho] = useState<"you" | "everyone">("you");
  const [kind, setKind] = useState<EventFilter>("all");
  const events = shownEvents(race.events, who === "you", kind);
  return (
    <div style={{ minWidth: 0 }}>
      <h2>What happened</h2>
      <div className="row" style={{ margin: "10px 0" }}>
        <Toggles
          label="Whose events"
          options={[
            ["you", "You"],
            ["everyone", "Everyone"],
          ]}
          value={who}
          onChange={setWho}
          small
        />
        <select aria-label="Kind of event" className="s" value={kind} onChange={(e) => setKind(e.target.value as EventFilter)}>
          {KINDS.map(([value, text]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </select>
      </div>
      <div className="feed" tabIndex={0} role="group" aria-label="Events">
        {events.map((event, i) => {
          const yours = event.kind === "overtake" ? event.about_you : null;
          return (
            <div className="fr" key={i}>
              <span className="r m">{event.lap_number !== events[i - 1]?.lap_number && `Lap ${event.lap_number}`}</span>
              <span
                className={yours === "gained" ? "r good" : yours === "lost" ? "r num3" : "r m"}
                aria-hidden
              >
                {yours === "gained" ? "▲" : yours === "lost" ? "▼" : "·"}
              </span>
              <span>{event.text}</span>
            </div>
          );
        })}
        {!events.length && <p className="m">Nothing of this kind was recorded.</p>}
      </div>
    </div>
  );
}
