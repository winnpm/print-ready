// Decodes the viewer mesh from GET /api/jobs/{id}/mesh (backend/app/store.py view_bytes):
// uint32 vertex count, uint32 face count, float32 positions (x, y, z), uint32 indices (a, b, c), little-endian.
import type { Risk, Severity } from "./types";

export interface ViewMesh {
  positions: Float32Array;
  indices: Uint32Array;
  faces: number;
}

export function decodeMesh(buffer: ArrayBuffer): ViewMesh {
  if (buffer.byteLength < 8) throw new Error("The mesh file is empty.");
  const view = new DataView(buffer);
  const nv = view.getUint32(0, true);
  const nf = view.getUint32(4, true);
  const need = 8 + nv * 12 + nf * 12;
  if (buffer.byteLength < need) throw new Error("The mesh file is cut short.");
  return {
    positions: new Float32Array(buffer.slice(8, 8 + nv * 12)),
    indices: new Uint32Array(buffer.slice(8 + nv * 12, need)),
    faces: nf,
  };
}

/** The faces a risk covers on the mesh the viewer shows (the simplified copy for big meshes). */
export function viewFaces(risk: Pick<Risk, "face_indices" | "display_face_indices">): number[] {
  return risk.display_face_indices ?? risk.face_indices ?? [];
}

const RANK: Record<Severity, number> = { critical: 3, warning: 2, info: 1 };

/** For every face, the worst severity of any risk that covers it (0 = none, 1 info, 2 warning, 3 critical). */
export function faceSeverity(
  faces: number,
  risks: Pick<Risk, "severity" | "face_indices" | "display_face_indices">[],
): Uint8Array {
  const out = new Uint8Array(faces);
  for (const r of risks) {
    const rank = RANK[r.severity];
    for (const f of viewFaces(r)) if (f < faces && out[f] < rank) out[f] = rank;
  }
  return out;
}

/**
 * A non-indexed copy of the triangles (3 corners per face), so each face can have its own colour.
 * `positions` must already be in print position.
 */
export function expandFaces(positions: Float32Array, indices: Uint32Array): Float32Array {
  const out = new Float32Array(indices.length * 3);
  for (let i = 0; i < indices.length; i++) {
    const v = indices[i] * 3;
    out[i * 3] = positions[v];
    out[i * 3 + 1] = positions[v + 1];
    out[i * 3 + 2] = positions[v + 2];
  }
  return out;
}
