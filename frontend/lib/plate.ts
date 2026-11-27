// Several parts on one plate: small helpers shared by the viewer and the page.
import * as THREE from "three";

import type { Job, Part } from "./types";

/** The box around every copy of every part: each part's placed box moved to each copy's spot. */
export function plateBox(parts: { part: Part; box: THREE.Box3 | null }[]): THREE.Box3 | null {
  let out: THREE.Box3 | null = null;
  for (const { part, box } of parts) {
    if (!box || box.isEmpty()) continue;
    for (const [x, y] of part.positions) {
      const moved = box.clone().translate(new THREE.Vector3(x, y, 0));
      out = out ? out.union(moved) : moved;
    }
  }
  return out;
}

/** Every copy on the plate. */
export function totalCopies(job: Pick<Job, "parts">): number {
  return job.parts.reduce((n, p) => n + p.copies, 0);
}

/** "3 parts, 7 copies" or "1 part" or "4 copies". */
export function plateWords(job: Pick<Job, "parts">): string {
  const n = job.parts.length;
  const copies = totalCopies(job);
  if (n === 1) return copies === 1 ? "1 part" : `${copies} copies`;
  return copies === n ? `${n} parts` : `${n} parts, ${copies} copies`;
}

/** The selected part's name, for labels that should say which part a tool acts on. */
export function selectedName(job: Pick<Job, "parts" | "selected">): string {
  return job.parts.find((p) => p.part_id === job.selected)?.name ?? "";
}
