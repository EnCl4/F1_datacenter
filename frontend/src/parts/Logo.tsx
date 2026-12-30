/** The logo and the name, as on every page (R1.1). */
export function Logo() {
  return (
    <span className="logo">
      <svg viewBox="0 0 48 48" width="34" height="34" aria-hidden="true">
        <path
          d="M8 43V7H25A10.5 10.5 0 0 1 25 28H8M22 28L30 41L35 33L39 37H47"
          fill="none"
          stroke="currentColor"
          strokeWidth="6"
          strokeLinejoin="round"
        />
        <circle cx="8" cy="28" r="6.5" fill="var(--me)" stroke="var(--bg)" strokeWidth="2.5" />
      </svg>
      <span>
        Racing
        <br />
        Data Center
      </span>
    </span>
  );
}
