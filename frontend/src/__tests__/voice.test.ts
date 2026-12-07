import { speakable } from "../lib/useVoice";

describe("speakable", () => {
  it("reads aviation identifiers the way they are spoken", () => {
    expect(speakable("AD 2023-12-05 applies to N123AB under 14 CFR § 39.19"))
      .toBe("A D 2023 dash 12 dash 05 applies to November 1 2 3 A B under 14 C F R section 39.19");
  });
});
