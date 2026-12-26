import { describe, expect, it } from "vitest";

import { counted, figureText, notCounted, tooFew } from "@/numbers";

// A number on the map is a count, a dash with its reason, or a share of too few (plan M4, "Zahlen")
describe("a figure", () => {
  it("shows a count as it is, none as 0", () => {
    expect(figureText(counted(0))).toBe("0");
    expect(figureText(counted(12500))).toBe("12.500");
  });

  it("shows what nobody counted as a dash with its reason, never as 0", () => {
    expect(figureText(notCounted("Das Fach zählt nur in der Schule."))).toBe("– (Das Fach zählt nur in der Schule.)");
    expect(figureText(counted(null, "Noch nicht gezählt."))).toBe("– (Noch nicht gezählt.)");
  });

  it("shows no share of too few", () => {
    expect(figureText(tooFew())).toBe("zu wenig");
  });
});
