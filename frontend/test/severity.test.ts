import { describe, expect, it } from "vitest";
import { SEVERITY } from "../lib/severity";

function luminance(hex: string) {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}

describe("severity", () => {
  it("has a word, an icon and a readable colour for each level", () => {
    expect(SEVERITY.critical.word).toBe("Critical");
    expect(SEVERITY.warning.word).toBe("Warning");
    expect(SEVERITY.info.word).toBe("Note");
    expect(SEVERITY.critical.icon).toBe("octagon");
    expect(SEVERITY.warning.icon).toBe("triangle");
    expect(SEVERITY.info.icon).toBe("circle");
    const panel = luminance("#1d1628"); // the dark theme's card background
    for (const s of Object.values(SEVERITY)) {
      expect((luminance(s.colour) + 0.05) / (panel + 0.05)).toBeGreaterThanOrEqual(4.5);
    }
  });
});
