/** Engine temperature, damage and wear of the engine parts (R3.6). */
import { MISSING, number } from "../../format";
import { known } from "../../live/types";
import { partName } from "../../live/warnings";
import { useLive, useStore } from "./common";

const WEAR: [key: string, name: string][] = [
  ["ice", "engine"], ["tc", "turbo"], ["mguh", "MGU-H"], ["mguk", "MGU-K"], ["es", "battery"],
  ["ce", "electronics"],
];
const FAULTS: Record<string, string> = {
  drs: "DRS fault",
  ers: "ERS fault",
  engine_blown: "Engine blown",
  engine_seized: "Engine seized",
};

const capital = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);

/** The temperature of the last minutes, with the usual one dashed. */
function Spark({ values, usual }: { values: number[]; usual: number | null | undefined }) {
  if (!values.length) return <svg width={150} height={40} />;
  const all = known(usual) ? [...values, usual] : values;
  const low = Math.min(...all);
  const range = Math.max(...all) - low || 1;
  const x = (i: number) => (i / (values.length - 1 || 1)) * 144 + 2;
  const y = (v: number) => 37 - ((v - low) / range) * 34;
  return (
    <svg width={150} height={40} aria-hidden="true">
      {known(usual) ? (
        <line x1="0" x2="150" y1={y(usual)} y2={y(usual)} stroke="var(--mut)" strokeDasharray="3 3" />
      ) : null}
      <path
        d={"M" + values.map((v, i) => `${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join("L")}
        fill="none"
        stroke="var(--ink)"
        strokeWidth="2"
      />
      <circle cx={x(values.length - 1)} cy={y(values.at(-1)!)} r="3.5" fill="var(--me)" />
    </svg>
  );
}

export function Health() {
  const car = useLive((s) => s.data.car);
  const earlier = useLive((s) => s.data.drive?.earlier);
  const history = useLive((s) => s.engine);
  const hot = useLive((s) => s.warnings.some((w) => w.id === "engine"));
  useStore();
  const usual = earlier?.engine_c;
  const damage = car?.damage
    ? Object.entries(car.damage)
        .flatMap(([part, value]) => (known(value) && value > 0 ? [{ part, value }] : []))
        .sort((a, b) => b.value - a.value)
    : null;
  const faults = (car?.faults ?? []).map((f) => FAULTS[f] ?? f);
  const worn = WEAR.flatMap(([key, name]) => {
    const value = car?.wear_parts?.[key];
    return known(value) ? [`${name} ${number(value)} %`] : [];
  });
  return (
    <section className="pan">
      <h2>Engine and damage</h2>
      <div className="health">
        <div>
          <div className={hot ? "v r hot" : "v r"}>
            {known(car?.engine_c) ? `${number(car.engine_c)} °C` : MISSING}
          </div>
          <div className="m">
            {hot ? "hot, " : ""}
            {known(usual) ? `usually ${number(usual)} °C here` : "usual temperature not known"}
          </div>
          {known(usual) && earlier?.engine_from ? <div className="m small">from {earlier.engine_from}</div> : null}
          <Spark values={history.map((p) => p.c)} usual={usual} />
        </div>
        <div>
          {faults.map((fault) => (
            <div key={fault} className="lo">
              {fault}
            </div>
          ))}
          {!damage ? (
            <p className="m">Damage: {MISSING}</p>
          ) : damage.length ? (
            damage.map(({ part, value }) => (
              <div key={part} className="damage">
                <span>{capital(partName(part))}</span>
                <div className="meter">
                  <i style={{ width: `${Math.min(100, value)}%` }} />
                </div>
                <span>{number(value)} %</span>
              </div>
            ))
          ) : (
            <p className="m">No damage</p>
          )}
          {worn.length ? <p className="m small">Worn: {worn.join(", ")}</p> : null}
        </div>
      </div>
    </section>
  );
}
