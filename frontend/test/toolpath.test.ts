import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { KINDS, KIND_COLOURS, KIND_LABELS, decodeToolpath, type ToolpathHeader } from "../lib/toolpath";

const fixture = (name: string) => join(process.cwd(), "test", "fixtures", name);
const bin = readFileSync(fixture("cube.toolpath.bin"));
const expected = JSON.parse(readFileSync(fixture("cube.toolpath.json"), "utf8")) as ToolpathHeader;
const tp = decodeToolpath(bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.byteLength) as ArrayBuffer);

describe("decodeToolpath", () => {
  it("reads the header", () => expect(tp.header).toEqual(expected));
  it("has the right number of segments and kinds", () => {
    expect(tp.kind.length).toBe(expected.segments);
    expect(tp.segments.length).toBe(expected.segments * 4);
    expect(tp.kind.every((k) => k < KINDS.length)).toBe(true);
  });
  it("has all layers, the last at z = 20", () => {
    expect(tp.header.layers.z.length).toBe(expected.layers.z.length);
    expect(tp.header.layers.z.at(-1)).toBeCloseTo(20, 3);
  });
  it("has layer ends that rise and finish at the last segment", () => {
    const n = tp.header.layers.z.length;
    expect(tp.header.layers.start[0]).toBe(0);
    let prev = 0;
    for (let i = 0; i < n; i++) {
      const end = tp.layerEnd(i);
      expect(end).toBeGreaterThan(prev);
      prev = end;
    }
    expect(tp.layerEnd(n - 1)).toBe(expected.segments);
    expect(() => tp.layerEnd(n)).toThrow();
  });
  it("keeps the segments inside a plausible bed area", () => {
    expect(Number.isFinite(tp.segments[0]) && Math.abs(tp.segments[0]) < 1000).toBe(true);
  });
  it("rejects other data", () => expect(() => decodeToolpath(new ArrayBuffer(16))).toThrow());
  it("has a colour and a plain label for every kind", () => {
    expect(KINDS.length).toBe(12);
    for (const k of KINDS) {
      expect(KIND_COLOURS[k]).toMatch(/^#[0-9a-f]{6}$/i);
      expect(KIND_LABELS[k].length).toBeGreaterThan(0);
    }
    expect(KINDS.map((k) => KIND_LABELS[k])).toEqual([
      "Outer wall", "Inner wall", "Overhang wall", "Infill", "Solid infill", "Top surface",
      "Bridge", "Gap fill", "Skirt or brim", "Support", "Support interface", "Other",
    ]);
  });
});
