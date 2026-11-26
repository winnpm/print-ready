import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { checkRotation, placedPositions } from "../lib/geometry";
import type { Matrix3 } from "../lib/types";

interface Case { name: string; positions: number[]; indices: number[]; rotation: Matrix3; placed: number[] }
const fixture = (name: string) => join(process.cwd(), "test", "fixtures", name);
const { cases } = JSON.parse(readFileSync(fixture("placement.json"), "utf8")) as { cases: Case[] };

describe("placedPositions", () => {
  it("has fixtures", () => expect(cases.length).toBe(6));
  for (const c of cases) {
    it(`matches the backend for ${c.name}`, () => {
      const out = placedPositions(new Float32Array(c.positions), c.indices, c.rotation);
      expect(out.length).toBe(c.placed.length);
      let worst = 0;
      for (let i = 0; i < out.length; i++) worst = Math.max(worst, Math.abs(out[i] - c.placed[i]));
      expect(worst).toBeLessThan(1e-4);
    });
  }
  it("rejects a stretch", () => {
    expect(() => placedPositions(new Float32Array(9), [0, 1, 2], [[2, 0, 0], [0, 1, 0], [0, 0, 1]])).toThrow();
  });
});

describe("checkRotation", () => {
  const I: Matrix3 = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
  it("accepts the identity and a quarter turn", () => {
    expect(checkRotation(I)).toBe(true);
    expect(checkRotation([[0, -1, 0], [1, 0, 0], [0, 0, 1]])).toBe(true);
  });
  it("rejects a mirror", () => expect(checkRotation([[-1, 0, 0], [0, 1, 0], [0, 0, 1]])).toBe(false));
  it("rejects a stretch and a skew", () => {
    expect(checkRotation([[2, 0, 0], [0, 1, 0], [0, 0, 1]])).toBe(false);
    expect(checkRotation([[1, 0.1, 0], [0, 1, 0], [0, 0, 1]])).toBe(false);
  });
  it("rejects wrong shapes and non-numbers", () => {
    expect(checkRotation([[1, 0], [0, 1]])).toBe(false);
    expect(checkRotation("x")).toBe(false);
    expect(checkRotation([[NaN, 0, 0], [0, 1, 0], [0, 0, 1]])).toBe(false);
  });
});
