import { useCallback, useState } from "react";

/** A number kept in localStorage, clamped to [min, max]. */
export function usePersistedNumber(key: string, fallback: number, min: number, max: number) {
  const clamp = useCallback((n: number) => Math.min(max, Math.max(min, n)), [min, max]);
  const [value, setValue] = useState(() => {
    const raw = Number(localStorage.getItem(key));
    return raw ? clamp(raw) : fallback;
  });
  const set = useCallback(
    (n: number) => {
      const next = clamp(Math.round(n * 10) / 10);
      setValue(next);
      localStorage.setItem(key, String(next));
    },
    [key, clamp],
  );
  return [value, set] as const;
}
