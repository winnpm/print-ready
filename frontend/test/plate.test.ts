import * as THREE from "three";
import { describe, expect, it } from "vitest";

import { plateBox, plateWords, selectedName, totalCopies } from "@/lib/plate";
import type { Part } from "@/lib/types";

const part = (id: string, positions: [number, number][]) =>
  ({ part_id: id, name: id === "p0" ? "Cube" : "Clip", copies: positions.length, positions,
     pinned: positions.map(() => false) }) as unknown as Part;

describe("plate helpers", () => {
  it("puts each part's box at every copy's spot", () => {
    const box = new THREE.Box3(new THREE.Vector3(-5, -5, 0), new THREE.Vector3(5, 5, 10));
    const out = plateBox([{ part: part("p0", [[-20, 0], [20, 0]]), box }, { part: part("p1", [[0, 30]]), box: null }])!;
    expect(out.min.toArray()).toEqual([-25, -5, 0]);
    expect(out.max.toArray()).toEqual([25, 5, 10]);
    expect(plateBox([{ part: part("p0", [[0, 0]]), box: null }])).toBeNull();
  });

  it("counts parts and copies in words", () => {
    expect(plateWords({ parts: [part("p0", [[0, 0]])] })).toBe("1 part");
    expect(plateWords({ parts: [part("p0", [[0, 0], [1, 1]])] })).toBe("2 copies");
    expect(plateWords({ parts: [part("p0", [[0, 0]]), part("p1", [[0, 0]])] })).toBe("2 parts");
    const three = { parts: [part("p0", [[0, 0], [1, 1]]), part("p1", [[0, 0]])], selected: "p1" };
    expect(plateWords(three)).toBe("2 parts, 3 copies");
    expect(totalCopies(three)).toBe(3);
    expect(selectedName(three)).toBe("Clip");
  });
});
