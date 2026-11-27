"use client";
// The cut tool: choose a direction and a position (the plane is drawn in the viewer), then keep one side, or keep
// both (the second piece becomes another part on the plate).
import { useEffect, useId, useRef, useState } from "react";

import * as api from "@/lib/api";
import { selectedName } from "@/lib/plate";
import { MAX_PARTS, type Job } from "@/lib/types";

export type CutAxis = "x" | "y" | "z";
export interface CutPlane { axis: CutAxis; position: number }

const AXES: [CutAxis, string, [string, string]][] = [
  ["z", "Across the height", ["bottom", "top"]],
  ["x", "Across the width", ["left", "right"]],
  ["y", "Across the depth", ["front", "back"]],
];

export function CutPanel({ job, busy, onPlane, onCut, onClose }: {
  job: Job;
  busy: boolean;
  onPlane: (plane: CutPlane | null) => void;
  onCut: (plane: CutPlane, keep: "lower" | "upper" | "both") => void;
  onClose: () => void;
}) {
  const id = useId();
  const [ranges, setRanges] = useState<Record<CutAxis, [number, number]> | null>(null);
  const [axis, setAxis] = useState<CutAxis>("z");
  const [position, setPosition] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const axisNow = useRef<CutAxis>("z");
  axisNow.current = axis;

  // Load the part's extent (again after a cut, scale or turn) and put the plane in the middle.
  useEffect(() => {
    let gone = false;
    api.cutRange(job.job_id).then((r) => {
      if (gone) return;
      setRanges(r);
      const [lo, hi] = r[axisNow.current];
      setPosition((lo + hi) / 2);
    }).catch((e) => !gone && setError(e instanceof Error ? e.message : String(e)));
    return () => { gone = true; };
  }, [job.job_id, job.model_key, job.settings_hash]);

  useEffect(() => {
    onPlane(ranges ? { axis, position } : null);
  }, [axis, position, ranges, onPlane]);
  useEffect(() => () => onPlane(null), [onPlane]);

  const [lo, hi] = ranges?.[axis] ?? [0, 1];
  const sides = AXES.find(([a]) => a === axis)![2];
  const pick = (a: CutAxis) => {
    setAxis(a);
    if (ranges) setPosition((ranges[a][0] + ranges[a][1]) / 2);
  };
  const from = position - lo, to = hi - position;

  return (
    <section className="cut-panel" aria-labelledby={`${id}-h`}>
      <div className="chat-head">
        <h2 id={`${id}-h`}>Cut {job.parts.length > 1 ? selectedName(job) : "the part"}</h2>
        <button type="button" className="link" onClick={onClose}>Close</button>
      </div>
      <p className="muted small">Cut a part that is too big for the bed, or give it a flat base. The red plane shows
        where the cut goes. You can undo it.</p>
      <fieldset className="cut-axes">
        <legend className="sr-only">Direction of the cut</legend>
        {AXES.map(([a, label]) => (
          <label key={a} className="choice">
            <input type="radio" name={`${id}-axis`} checked={axis === a} onChange={() => pick(a)} />
            <span>{label}</span>
          </label>
        ))}
      </fieldset>
      <label htmlFor={`${id}-pos`} className="small">
        Position: {from.toFixed(1)} mm from the {sides[0]}, {to.toFixed(1)} mm from the {sides[1]}
      </label>
      <input id={`${id}-pos`} type="range" min={lo} max={hi} step={Math.max((hi - lo) / 400, 0.05)} value={position}
             onChange={(e) => setPosition(Number(e.target.value))} disabled={!ranges} />
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row-actions">
        <button type="button" className="primary" disabled={busy || !ranges} onClick={() => onCut({ axis, position }, "lower")}>
          Keep the {sides[0]}
        </button>
        <button type="button" className="primary" disabled={busy || !ranges} onClick={() => onCut({ axis, position }, "upper")}>
          Keep the {sides[1]}
        </button>
        <button type="button" disabled={busy || !ranges || job.parts.length >= MAX_PARTS}
                title={job.parts.length >= MAX_PARTS ? `A plate holds up to ${MAX_PARTS} parts`
                                                     : "Keep both pieces as two parts on the plate"}
                onClick={() => onCut({ axis, position }, "both")}>
          Keep both
        </button>
      </div>
    </section>
  );
}
