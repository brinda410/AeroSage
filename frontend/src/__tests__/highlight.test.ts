import { findQuote } from "../lib/highlight";

describe("findQuote", () => {
  const page = "Within 100 hours time-in-service, do a detailed visual inspection of the main landing gear\ntrunnion fitting for cracking.";

  it("matches across PDF line breaks and case", () => {
    const span = findQuote(page, "detailed visual inspection of the Main Landing Gear trunnion fitting");
    expect(span).not.toBeNull();
    expect(page.slice(span![0], span![1])).toBe("detailed visual inspection of the main landing gear\ntrunnion fitting");
  });

  it("returns null when the quote is absent", () => {
    expect(findQuote(page, "inspect every 10 hours")).toBeNull();
  });

  it("normalizes curly quotes", () => {
    expect(findQuote("the pilot’s inadequate planning", "pilot's inadequate")).not.toBeNull();
  });
});
