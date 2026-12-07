import { useRef, type KeyboardEvent, type PointerEvent } from "react";

type Props = {
  label: string;
  value: number;
  min: number;
  max: number;
  /** Keyboard step in the same unit as value. */
  step?: number;
  /** Converts a pointer x position (relative to the container's left edge) into a value. */
  fromPointer: (x: number, containerWidth: number) => number;
  onChange: (value: number) => void;
  onReset?: () => void;
};

/** Vertical drag handle. Pointer drag, arrow keys, Home/End, double-click to reset. */
export function Splitter({ label, value, min, max, step = 2, fromPointer, onChange, onReset }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const frame = useRef(0);

  function onPointerDown(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    const handle = ref.current;
    const box = handle?.parentElement?.getBoundingClientRect();
    if (!handle || !box) return;
    e.preventDefault();
    handle.setPointerCapture(e.pointerId);
    document.body.classList.add("resizing");
    const move = (ev: globalThis.PointerEvent) => {
      cancelAnimationFrame(frame.current);
      frame.current = requestAnimationFrame(() => onChange(fromPointer(ev.clientX - box.left, box.width)));
    };
    const up = () => {
      cancelAnimationFrame(frame.current);
      document.body.classList.remove("resizing");
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", up);
      handle.removeEventListener("pointercancel", up);
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up);
    handle.addEventListener("pointercancel", up);
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const big = e.shiftKey ? 5 : 1;
    const next =
      e.key === "ArrowLeft" ? value - step * big
      : e.key === "ArrowRight" ? value + step * big
      : e.key === "Home" ? min
      : e.key === "End" ? max
      : null;
    if (next === null) return;
    e.preventDefault();
    onChange(next);
  }

  return (
    <div
      ref={ref}
      className="splitter"
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuenow={Math.round(value)}
      aria-valuemin={min}
      aria-valuemax={max}
      tabIndex={0}
      title="Drag to resize · double-click to reset"
      onPointerDown={onPointerDown}
      onKeyDown={onKeyDown}
      onDoubleClick={onReset}
    />
  );
}
