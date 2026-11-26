"use client";
// Print preview controls: the layer slider (with that layer's height and time) and the legend of move kinds,
// each with its filament and approximate time, switchable on and off.
import { useId } from "react";

import { duration, grams } from "@/lib/format";
import { KIND_COLOURS, KIND_LABELS, KINDS, type DecodedToolpath } from "@/lib/toolpath";

export function LayerSlider({ toolpath, layer, onLayer }: {
  toolpath: DecodedToolpath;
  layer: number;
  onLayer: (layer: number) => void;
}) {
  const id = useId();
  const layers = toolpath.header.layers.z.length;
  if (!layers) return null;
  const z = toolpath.header.layers.z[layer] ?? 0;
  const t = (toolpath.header.layer_time_s[layer] ?? []).reduce((a, b) => a + b, 0);
  return (
    <div className="layer-slider">
      <label htmlFor={id}>Layer {layer + 1} of {layers}</label>
      <input id={id} type="range" min={0} max={layers - 1} value={layer}
             onChange={(e) => onLayer(Number(e.target.value))}
             aria-valuetext={`Layer ${layer + 1} of ${layers}, ${z.toFixed(2)} mm`} />
      <span className="muted small">{z.toFixed(2)} mm up · about {duration(t)} for this layer</span>
    </div>
  );
}

export function KindLegend({ toolpath, hidden, onToggle }: {
  toolpath: DecodedToolpath;
  hidden: ReadonlySet<number>;
  onToggle: (kind: number) => void;
}) {
  const { grams: g, time_s: t, thinned } = toolpath.header;
  const present = KINDS.map((k, i) => ({ k, i })).filter(({ k }) => (g[k] ?? 0) > 0 || (t[k] ?? 0) > 0);
  return (
    <fieldset className="legend">
      <legend>What the printer lays down</legend>
      {present.map(({ k, i }) => (
        <label key={k} className="legend-row">
          <input type="checkbox" checked={!hidden.has(i)} onChange={() => onToggle(i)} />
          <span className="swatch" style={{ background: KIND_COLOURS[k] }} aria-hidden="true" />
          <span className="legend-name">{KIND_LABELS[k]}</span>
          <span className="legend-num">{grams(g[k] ?? 0)}</span>
          <span className="legend-num">~{duration(t[k] ?? 0)}</span>
        </label>
      ))}
      <p className="muted small">Times per kind are approximate (from move lengths and speeds).
        {thinned ? " Some infill moves are left out of the drawing to keep it fast." : ""}</p>
    </fieldset>
  );
}
