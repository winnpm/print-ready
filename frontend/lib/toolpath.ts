// Decodes the binary toolpath written by Toolpath.to_bytes() in backend/app/planning/toolpath.py.
// Layout: "PRTP", uint32 LE header length, JSON header, pad to 4 bytes, float32 segments (x0,y0,x1,y1),
// then one uint8 kind per segment.

export const KINDS = [
  "outer_wall", "inner_wall", "overhang_wall", "infill", "solid_infill", "top_surface",
  "bridge", "gap_fill", "skirt_brim", "support", "support_interface", "other",
] as const;
export type Kind = (typeof KINDS)[number];

export const KIND_LABELS: Record<Kind, string> = {
  outer_wall: "Outer wall",
  inner_wall: "Inner wall",
  overhang_wall: "Overhang wall",
  infill: "Infill",
  solid_infill: "Solid infill",
  top_surface: "Top surface",
  bridge: "Bridge",
  gap_fill: "Gap fill",
  skirt_brim: "Skirt or brim",
  support: "Support",
  support_interface: "Support interface",
  other: "Other",
};

export const KIND_COLOURS: Record<Kind, string> = {
  outer_wall: "#e8590c",
  inner_wall: "#f59f00",
  overhang_wall: "#c2255c",
  infill: "#868e96",
  solid_infill: "#7048e8",
  top_surface: "#fcc419",
  bridge: "#1098ad",
  gap_fill: "#f783ac",
  skirt_brim: "#2f9e44",
  support: "#4dabf7",
  support_interface: "#1971c2",
  other: "#adb5bd",
};

export interface ToolpathHeader {
  version: number;
  kinds: string[];
  segments: number;
  layers: { z: number[]; start: number[] };
  grams: Record<string, number>;
  time_s: Record<string, number>;
  layer_time_s: number[][];
  travel_s: number;
  times_are_approximate: boolean;
  thinned: boolean;
  settings_hash: string;
}

export interface DecodedToolpath {
  header: ToolpathHeader;
  /** N * 4 floats: x0, y0, x1, y1 */
  segments: Float32Array;
  /** N values, an index into KINDS */
  kind: Uint8Array;
  /** The segment index where layer `i` ends (the start of layer i + 1, or the segment count for the last layer). */
  layerEnd(i: number): number;
}

export function decodeToolpath(buffer: ArrayBuffer): DecodedToolpath {
  const view = new DataView(buffer);
  if (buffer.byteLength < 8 || String.fromCharCode(...new Uint8Array(buffer, 0, 4)) !== "PRTP") {
    throw new Error("This is not a print preview file.");
  }
  const headLen = view.getUint32(4, true);
  const header = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 8, headLen))) as ToolpathHeader;
  const offset = 8 + headLen + ((4 - ((8 + headLen) % 4)) % 4);
  const n = header.segments;
  if (buffer.byteLength < offset + n * 16 + n) throw new Error("The print preview file is cut short.");
  // The offset is a multiple of 4, so the float array can be a view on the buffer without copying.
  const segments = new Float32Array(buffer, offset, n * 4);
  const kind = new Uint8Array(buffer, offset + n * 16, n);
  const starts = header.layers.start;
  return {
    header,
    segments,
    kind,
    layerEnd(i: number): number {
      if (!Number.isInteger(i) || i < 0 || i >= starts.length) throw new RangeError(`No layer ${i}`);
      return i + 1 < starts.length ? starts[i + 1] : n;
    },
  };
}
