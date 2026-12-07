import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Splitter } from "../components/Splitter";

function Harness() {
  const [v, setV] = useState(50);
  return (
    <Splitter
      label="Resize"
      value={v}
      min={30}
      max={70}
      fromPointer={(x, w) => (x / w) * 100}
      onChange={(n) => setV(Math.min(70, Math.max(30, n)))}
      onReset={() => setV(46)}
    />
  );
}

describe("Splitter", () => {
  it("resizes with the keyboard and resets on double-click", () => {
    render(<Harness />);
    const handle = screen.getByRole("separator", { name: "Resize" });
    fireEvent.keyDown(handle, { key: "ArrowRight" });
    expect(handle.getAttribute("aria-valuenow")).toBe("52");
    fireEvent.keyDown(handle, { key: "ArrowLeft", shiftKey: true });
    expect(handle.getAttribute("aria-valuenow")).toBe("42");
    fireEvent.keyDown(handle, { key: "End" });
    expect(handle.getAttribute("aria-valuenow")).toBe("70");
    fireEvent.doubleClick(handle);
    expect(handle.getAttribute("aria-valuenow")).toBe("46");
  });
});
