// Mirrors compatibility_warnings in backend/app/profiles/__init__.py, so the Settings card can warn
// while the user is choosing, before anything is sent.
import type { MaterialProfile, PrinterProfile } from "./types";

export function compatibilityWarnings(
  p: Pick<PrinterProfile, "name" | "max_bed_c" | "enclosed" | "hardened_nozzle" | "nozzles_mm">,
  m: Pick<MaterialProfile, "name" | "bed_c" | "needs_enclosure" | "abrasive">,
  nozzle?: number,
): string[] {
  const out: string[] = [];
  const maxBed = p.max_bed_c ?? 100;
  if (m.bed_c > maxBed) {
    out.push(`${m.name} needs a ${Math.round(m.bed_c)} °C bed, but the ${p.name} only reaches ${Math.round(maxBed)} °C.`);
  }
  if (m.needs_enclosure && !p.enclosed) out.push(`${m.name} warps and cracks without an enclosure, and the ${p.name} is open.`);
  if (m.abrasive && !p.hardened_nozzle) out.push(`${m.name} wears out a standard nozzle. Fit a hardened nozzle on the ${p.name} first.`);
  const nozzles = p.nozzles_mm ?? [0.4];
  if (nozzle !== undefined && !nozzles.includes(nozzle)) {
    out.push(`The ${p.name} takes ${nozzles.join(", ")} mm nozzles, not ${nozzle} mm.`);
  }
  return out;
}
