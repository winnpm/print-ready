// Numbers and durations as people read them.

export function duration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  const rest = m % 60;
  if (h < 24) return rest ? `${h} h ${rest} min` : `${h} h`;
  const d = Math.floor(h / 24);
  return `${d} d ${h % 24} h`;
}

export function grams(g: number): string {
  if (g >= 1000) return `${(g / 1000).toFixed(2)} kg`;
  if (g >= 10) return `${Math.round(g)} g`;
  return `${g.toFixed(1)} g`;
}

export function metres(mm: number): string {
  return mm >= 1000 ? `${(mm / 1000).toFixed(1)} m` : `${Math.round(mm)} mm`;
}

export function money(amount: number, currency: string): string {
  return `${amount.toFixed(2)} ${currency}`;
}

export function size(mm: readonly number[]): string {
  return mm.map((v) => (v >= 100 ? v.toFixed(0) : v.toFixed(1))).join(" × ") + " mm";
}

export function area(mm2: number): string {
  return mm2 >= 100 ? `${Math.round(mm2)} mm²` : `${mm2.toFixed(1)} mm²`;
}

/** Layer heights a nozzle allows (25% to 75% of the nozzle, in steps of 0.02 mm, like the backend check). */
export function layerChoices(nozzle: number): number[] {
  const out: number[] = [];
  const lo = Math.ceil((0.25 * nozzle) / 0.02 - 1e-9);
  const hi = Math.floor((0.75 * nozzle) / 0.02 + 1e-9);
  for (let k = lo; k <= hi; k++) out.push(Math.round(k * 0.02 * 100) / 100);
  return out;
}
