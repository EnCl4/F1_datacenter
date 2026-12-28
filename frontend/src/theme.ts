/**
 * Dark or light (R1.2): the mode of Windows until the driver chooses, then what was chosen.
 *
 * `index.html` sets it once before the first drawing, with the same rule and the same key.
 */
import { useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "rdc-theme";

const windowsIsDark = () => window.matchMedia("(prefers-color-scheme: dark)");

function chosen(): Theme | null {
  try {
    const value = window.localStorage.getItem(KEY);
    return value === "dark" || value === "light" ? value : null;
  } catch {
    return null;
  }
}

const now = (): Theme => chosen() ?? (windowsIsDark().matches ? "dark" : "light");

/** The mode on the screen, and a function that changes it to the other one. */
export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(now);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  // As long as nothing was chosen, follow Windows.
  useEffect(() => {
    const windows = windowsIsDark();
    const follow = () => setTheme(now());
    windows.addEventListener("change", follow);
    return () => windows.removeEventListener("change", follow);
  }, []);

  const change = () => {
    const other = theme === "dark" ? "light" : "dark";
    try {
      window.localStorage.setItem(KEY, other);
    } catch {
      // Not remembered, but changed.
    }
    setTheme(other);
  };
  return [theme, change];
}
