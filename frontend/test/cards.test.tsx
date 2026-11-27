import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EstimateCard } from "@/components/cards/EstimateCard";
import { RisksCard } from "@/components/cards/RisksCard";
import { layerChoices } from "@/lib/format";
import { faceSeverity } from "@/lib/mesh";
import type { Job } from "@/lib/types";

afterEach(cleanup);

function job(overrides: Partial<Job> = {}): Job {
  return {
    job_id: "j1", workspace_id: "w", name: "Bracket", filename: "bracket.stl", source_format: "stl",
    created: 0, updated: 0, version: 2,
    stats: { size: [40, 10, 15], volume_mm3: 1, volume_approximate: false, area_mm2: 1, triangles: 20, bodies: 1 },
    units: { unit: "mm", scale_to_mm: 1, confidence: "high", reason: "" },
    repair: { merged_vertices: 0, removed_degenerate_faces: 0, removed_duplicate_faces: 0, fixed_winding: false,
              flipped_normals: false, filled_holes: 0, watertight: true },
    model_key: "m", view_simplified: false,
    settings: {} as Job["settings"], settings_hash: "h2", orientation_key: "o",
    context: { use: null, environment: null, priorities: [], flexible: false },
    settings_reviewed: true, material_chosen: false, undo: [], undo_label: null,
    parts: [{ part_id: "p0", name: "Bracket", filename: "bracket.stl", source_format: "stl",
              stats: { size: [40, 10, 15], volume_mm3: 1, volume_approximate: false, area_mm2: 1, triangles: 20, bodies: 1 },
              units: { unit: "mm", scale_to_mm: 1, confidence: "high", reason: "" },
              repair: { merged_vertices: 0, removed_degenerate_faces: 0, removed_duplicate_faces: 0, fixed_winding: false,
                        flipped_normals: false, filled_holes: 0, watertight: true },
              model_key: "m", view_simplified: false, rotation: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], copies: 1,
              positions: [[0, 0]], pinned: [false] }],
    selected: "p0", next_part: 1,
    results: {
      risks: {
        risks: [
          { id: "tipping-1", type: "tipping", severity: "critical", title: "Will tip over", explanation: "Weight outside.",
            suggestion: "Rotate it.", face_indices: [1], display_face_indices: null, location: [0, 0, 0], metrics: {},
            part_id: "p0" },
          { id: "bridge-1", type: "bridge", severity: "info", title: "Short bridge", explanation: "Held at edges.",
            suggestion: "Fine.", face_indices: [2], display_face_indices: null, location: [0, 0, 5], metrics: {},
            part_id: "p0" },
        ],
        summary: "1 critical problem, 1 note", settings_hash: "h2", not_checked: [],
      },
      orientations: null, orientations_key: "", recommendation: null, recommendation_hash: "",
      estimate: null, toolpath_hash: "", saver: null,
    },
    stale: [], readiness: { model_ok: true, risks_checked: true, critical: 1, warnings: 0, settings_reviewed: true,
                            estimate_fresh: false, ready: false },
    ...overrides,
  };
}

const noop = () => undefined;

describe("RisksCard", () => {
  it("names each severity in words, not only colour", () => {
    render(<RisksCard job={job()} selectedId={null} onSelect={noop} onRecheck={noop} onScale={noop} busy={false} />);
    expect(screen.getByText("Critical")).toBeTruthy();
    expect(screen.getByText("Note")).toBeTruthy();
    expect(screen.getByText("1 critical problem, 1 note")).toBeTruthy();
  });

  it("shows the explanation and fix of the selected risk and toggles it off", () => {
    const onSelect = vi.fn();
    const { rerender } = render(
      <RisksCard job={job()} selectedId={null} onSelect={onSelect} onRecheck={noop} onScale={noop} busy={false} />);
    fireEvent.click(screen.getByRole("button", { name: /Will tip over/ }));
    expect(onSelect).toHaveBeenCalledWith("tipping-1");
    rerender(<RisksCard job={job()} selectedId="tipping-1" onSelect={onSelect} onRecheck={noop} onScale={noop} busy={false} />);
    expect(screen.getByText("Weight outside.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Will tip over/ }));
    expect(onSelect).toHaveBeenLastCalledWith(null);
  });

  it("marks a check made for older settings", () => {
    const onRecheck = vi.fn();
    render(<RisksCard job={job({ stale: ["risks"] })} selectedId={null} onSelect={noop} onRecheck={onRecheck}
                      onScale={noop} busy={false} />);
    expect(screen.getByText(/This check is out of date/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    expect(onRecheck).toHaveBeenCalled();
  });

  it("offers to scale a part that looks designed in inches", () => {
    const onScale = vi.fn();
    const inches = job({ units: { unit: "inch", scale_to_mm: 25.4, confidence: "medium", reason: "Small." } });
    inches.results.risks!.risks = [{ id: "units-1", type: "units", severity: "warning", title: "The size looks wrong",
      explanation: "Small.", suggestion: "Scale it.", face_indices: [], display_face_indices: null, location: null, metrics: {},
      part_id: "p0" }];
    render(<RisksCard job={inches} selectedId="units-1" onSelect={noop} onRecheck={noop} onScale={onScale} busy={false} />);
    fireEvent.click(screen.getByRole("button", { name: /Scale to millimetres/ }));
    expect(onScale).toHaveBeenCalledWith(25.4);
  });
});

describe("EstimateCard", () => {
  const estimate = { source: "slicer" as const, rough_reason: null, time_s: 3720, filament_mm: 1300, filament_g: 3.9,
    part_g: 3.8, support_g: 0, adhesion_g: 0.1, cost: 0.08, currency: "USD", simplified: false,
    note: "Time and filament are PrusaSlicer's estimate", settings_hash: "h1", gcode_available: true,
    parts: [] as { part_id: string; name: string; copies: number; time_s: number; filament_g: number; cost: number }[] };

  it("never shows an out-of-date estimate as current", () => {
    const j = job({ stale: ["estimate", "toolpath"] });
    j.results.estimate = estimate;
    render(<EstimateCard job={j} busy={false} gcodeHref="/x" onSlice={noop} onPreview={noop} />);
    expect(screen.getByText(/These numbers are out of date/)).toBeTruthy();
    expect(screen.getByLabelText("Out-of-date estimate")).toBeTruthy();
    expect(screen.queryByText("Download G-code")).toBeNull();
  });

  it("labels a rough estimate with its reason", () => {
    const j = job();
    j.results.estimate = { ...estimate, settings_hash: "h2", source: "rough", rough_reason: "PrusaSlicer took too long." };
    render(<EstimateCard job={j} busy={false} gcodeHref="/x" onSlice={noop} onPreview={noop} />);
    expect(screen.getByText("Rough estimate.")).toBeTruthy();
    expect(screen.getByText(/PrusaSlicer took too long/)).toBeTruthy();
    expect(screen.getAllByText("1 h 2 min").length).toBe(2); // the card's status line and its body
  });
});

describe("EstimateCard on a plate", () => {
  it("shows each part's share when the plate has several parts", () => {
    const j = job();
    j.results.estimate = { source: "slicer", rough_reason: null, time_s: 3600, filament_mm: 1000, filament_g: 12,
      part_g: 12, support_g: 0, adhesion_g: 0, cost: 0.24, currency: "USD", simplified: false, note: "n",
      settings_hash: "h2", gcode_available: true,
      parts: [{ part_id: "p0", name: "Bracket", copies: 3, time_s: 2400, filament_g: 9, cost: 0.18 },
              { part_id: "p1", name: "Clip", copies: 1, time_s: 1200, filament_g: 3, cost: 0.06 }] };
    render(<EstimateCard job={j} busy={false} gcodeHref="/x" onSlice={noop} onPreview={noop} />);
    expect(screen.getByRole("rowheader", { name: "Bracket ×3" })).toBeTruthy();
    expect(screen.getByRole("rowheader", { name: "Clip" })).toBeTruthy();
    expect(screen.getByText(/so they are approximate/)).toBeTruthy();
  });
});

describe("helpers", () => {
  it("offers only layer heights the backend accepts", () => {
    expect(layerChoices(0.4)).toEqual([0.1, 0.12, 0.14, 0.16, 0.18, 0.2, 0.22, 0.24, 0.26, 0.28, 0.3]);
    for (const n of [0.2, 0.25, 0.6, 0.8]) {
      for (const l of layerChoices(n)) expect(l >= 0.25 * n - 1e-9 && l <= 0.75 * n + 1e-9).toBe(true);
    }
  });

  it("colours each face by its worst risk", () => {
    const ranks = faceSeverity(4, [
      { severity: "info", face_indices: [0, 1] },
      { severity: "critical", face_indices: [1], display_face_indices: null },
      { severity: "warning", face_indices: [9], display_face_indices: [3] },
    ]);
    expect(Array.from(ranks)).toEqual([1, 3, 0, 2]);
  });
});
