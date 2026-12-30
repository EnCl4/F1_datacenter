import type { ReactNode } from "react";

/** One of a few choices, as buttons; the chosen one is pressed. */
export function Toggles<T extends string>({
  label,
  options,
  value,
  onChange,
  small = false,
}: {
  /** Says what is chosen, for a screen reader. */
  label: string;
  options: readonly (readonly [T, string])[];
  value: T;
  onChange: (value: T) => void;
  small?: boolean;
}) {
  return (
    <div className="row" role="group" aria-label={label}>
      {options.map(([option, text]) => (
        <button
          key={option}
          type="button"
          className={small ? "s" : undefined}
          aria-pressed={option === value}
          onClick={() => onChange(option)}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

/** On or off. */
export function Switch({
  checked,
  disabled,
  onChange,
  children,
}: {
  checked: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      role="switch"
      className="sw"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
    >
      <span className="kn" />
      {children}
    </button>
  );
}
