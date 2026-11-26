// Mirrors backend/app/geometry/transform.py (check_rotation, placed).
import type { Matrix3 } from "./types";

export const ROTATION_TOLERANCE = 1e-6;

/** True when `r` is a 3x3 matrix of finite numbers that is orthonormal (within 1e-6) with determinant 1. */
export function checkRotation(r: unknown): r is Matrix3 {
  if (!Array.isArray(r) || r.length !== 3) return false;
  const m: number[][] = [];
  for (const row of r) {
    if (!Array.isArray(row) || row.length !== 3) return false;
    if (!row.every((v) => typeof v === "number" && Number.isFinite(v))) return false;
    m.push(row as number[]);
  }
  // r @ r.T must be the identity
  for (let i = 0; i < 3; i++) {
    for (let j = 0; j < 3; j++) {
      let dot = 0;
      for (let k = 0; k < 3; k++) dot += m[i][k] * m[j][k];
      if (Math.abs(dot - (i === j ? 1 : 0)) > ROTATION_TOLERANCE) return false;
    }
  }
  const det =
    m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) -
    m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) +
    m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
  return Math.abs(det - 1) <= ROTATION_TOLERANCE;
}

/**
 * Area-weighted centroid of the triangles, the same as trimesh's `mesh.centroid`
 * (not the mean of the vertices). Falls back to the vertex mean if the total area is 0.
 */
export function areaCentroid(positions: ArrayLike<number>, indices: ArrayLike<number>): [number, number, number] {
  let sx = 0, sy = 0, sz = 0, total = 0;
  for (let t = 0; t + 2 < indices.length; t += 3) {
    const a = indices[t] * 3, b = indices[t + 1] * 3, c = indices[t + 2] * 3;
    const ux = positions[b] - positions[a], uy = positions[b + 1] - positions[a + 1], uz = positions[b + 2] - positions[a + 2];
    const vx = positions[c] - positions[a], vy = positions[c + 1] - positions[a + 1], vz = positions[c + 2] - positions[a + 2];
    const cx = uy * vz - uz * vy, cy = uz * vx - ux * vz, cz = ux * vy - uy * vx;
    const area = 0.5 * Math.hypot(cx, cy, cz);
    sx += area * (positions[a] + positions[b] + positions[c]) / 3;
    sy += area * (positions[a + 1] + positions[b + 1] + positions[c + 1]) / 3;
    sz += area * (positions[a + 2] + positions[b + 2] + positions[c + 2]) / 3;
    total += area;
  }
  if (total > 0) return [sx / total, sy / total, sz / total];
  const n = positions.length / 3;
  if (n === 0) return [0, 0, 0];
  let mx = 0, my = 0, mz = 0;
  for (let i = 0; i < positions.length; i += 3) {
    mx += positions[i];
    my += positions[i + 1];
    mz += positions[i + 2];
  }
  return [mx / n, my / n, mz / n];
}

/**
 * Vertices in print position: rotated about the (area-weighted) centroid, dropped so the lowest
 * point is z = 0, and centred on x and y. Returns a new array; the input is not changed.
 * Throws if `rotation` is not a proper rotation.
 */
export function placedPositions(positions: Float32Array, indices: ArrayLike<number>, rotation: Matrix3): Float32Array {
  if (!checkRotation(rotation)) throw new Error("The rotation must be a pure rotation (no stretch, skew or mirror).");
  const [cx, cy, cz] = areaCentroid(positions, indices);
  const out = new Float32Array(positions.length);
  const r = rotation;
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity;
  // Keep full precision until the shift is applied.
  const tmp = new Float64Array(positions.length);
  for (let i = 0; i < positions.length; i += 3) {
    const x = positions[i] - cx, y = positions[i + 1] - cy, z = positions[i + 2] - cz;
    const px = r[0][0] * x + r[0][1] * y + r[0][2] * z;
    const py = r[1][0] * x + r[1][1] * y + r[1][2] * z;
    const pz = r[2][0] * x + r[2][1] * y + r[2][2] * z;
    tmp[i] = px; tmp[i + 1] = py; tmp[i + 2] = pz;
    if (px < minX) minX = px;
    if (px > maxX) maxX = px;
    if (py < minY) minY = py;
    if (py > maxY) maxY = py;
    if (pz < minZ) minZ = pz;
  }
  if (positions.length === 0) return out;
  const sx = -(minX + maxX) / 2, sy = -(minY + maxY) / 2, sz = -minZ;
  for (let i = 0; i < tmp.length; i += 3) {
    out[i] = tmp[i] + sx;
    out[i + 1] = tmp[i + 1] + sy;
    out[i + 2] = tmp[i + 2] + sz;
  }
  return out;
}
