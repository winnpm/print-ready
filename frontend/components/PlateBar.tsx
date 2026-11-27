"use client";
// The parts on the plate: pick the part the cards act on, set copies, rename, remove, add another model,
// arrange the plate, and switch the viewer to Move parts.
import { useId, useRef, useState } from "react";

import { MAX_COPIES, MAX_PARTS, type Job, type Sample } from "@/lib/types";

const NUDGE_MM = 5;
const NUDGES: [string, string, number, number][] = [
  ["←", "left", -NUDGE_MM, 0], ["→", "right", NUDGE_MM, 0], ["↑", "back", 0, NUDGE_MM], ["↓", "front", 0, -NUDGE_MM],
];

export function PlateBar({ job, samples, busy, moveMode, onSelect, onCopies, onRename, onRemove, onAddFile, onAddSample,
                           onArrange, onMoveMode, onNudge }: {
  job: Job;
  samples: Sample[];
  busy: boolean;
  moveMode: boolean;
  onSelect: (partId: string) => void;
  onCopies: (partId: string, copies: number) => void;
  onRename: (partId: string, name: string) => void;
  onRemove: (partId: string) => void;
  onAddFile: (file: File) => void;
  onAddSample: (file: string) => void;
  onArrange: () => void;
  onMoveMode: (on: boolean) => void;
  /** Move a copy by (dx, dy) mm: the way to move parts without dragging */
  onNudge: (partId: string, index: number, dx: number, dy: number) => void;
}) {
  const id = useId();
  const fileRef = useRef<HTMLInputElement>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [copy, setCopy] = useState(0);
  const current = job.parts.find((p) => p.part_id === job.selected) ?? job.parts[0];
  const copyIndex = Math.min(copy, current.copies - 1);
  const full = job.parts.length >= MAX_PARTS;
  const several = job.parts.length > 1 || job.parts.some((p) => p.copies > 1);
  const pinned = job.parts.some((p) => p.pinned.some(Boolean));
  return (
    <section className="plate-bar" aria-label="Parts on the plate">
      <ul className="plate-parts">
        {job.parts.map((p) => {
          const current = p.part_id === job.selected;
          return (
            <li key={p.part_id} className={current ? "plate-part current" : "plate-part"}>
              {editing === p.part_id ? (
                <form onSubmit={(e) => {
                  e.preventDefault();
                  const name = String(new FormData(e.currentTarget).get("name") ?? "").trim();
                  if (name && name !== p.name) onRename(p.part_id, name);
                  setEditing(null);
                }}>
                  <label className="sr-only" htmlFor={`${id}-name-${p.part_id}`}>New name for {p.name}</label>
                  <input id={`${id}-name-${p.part_id}`} name="name" defaultValue={p.name} autoFocus maxLength={80}
                         onBlur={() => setEditing(null)} onKeyDown={(e) => e.key === "Escape" && setEditing(null)} />
                </form>
              ) : (
                <button type="button" className="plate-pick" aria-pressed={current} disabled={busy}
                        onClick={() => (current ? setEditing(p.part_id) : onSelect(p.part_id))}
                        title={current ? "Selected: the cards, the cut tool and scaling act on this part. Click to rename."
                                       : "Select this part"}>
                  {p.name}
                </button>
              )}
              <label className="copies">
                <span className="sr-only">Copies of {p.name}</span>
                <span aria-hidden="true">×</span>
                <input type="number" min={1} max={MAX_COPIES} step={1} defaultValue={p.copies} key={`${p.copies}`}
                       disabled={busy}
                       onBlur={(e) => {
                         const n = Math.round(Number(e.target.value));
                         if (n >= 1 && n <= MAX_COPIES && n !== p.copies) onCopies(p.part_id, n);
                         else e.target.value = String(p.copies);
                       }}
                       onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />
              </label>
              {job.parts.length > 1 && (
                <button type="button" className="icon" aria-label={`Remove ${p.name} from the plate`} disabled={busy}
                        onClick={() => onRemove(p.part_id)}>×</button>
              )}
            </li>
          );
        })}
      </ul>
      <div className="plate-actions">
        <button type="button" disabled={busy || full} onClick={() => fileRef.current?.click()}
                title={full ? `A plate holds up to ${MAX_PARTS} parts` : "Add another model to this plate"}>
          + Add part
        </button>
        <input ref={fileRef} type="file" accept=".stl,.3mf,.obj,.step,.stp" hidden
               onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) onAddFile(f); }} />
        {samples.length > 0 && (
          <>
            <label className="sr-only" htmlFor={`${id}-sample`}>Add a sample model</label>
            <select id={`${id}-sample`} value="" disabled={busy || full}
                    onChange={(e) => e.target.value && onAddSample(e.target.value)}>
              <option value="">Add a sample…</option>
              {samples.map((s) => <option key={s.file} value={s.file}>{s.label}</option>)}
            </select>
          </>
        )}
        {several && (
          <>
            <button type="button" aria-pressed={moveMode} onClick={() => onMoveMode(!moveMode)}
                    title="Drag copies on the bed. A copy you move keeps its spot until you choose Arrange.">
              ✥ Move parts
            </button>
            <button type="button" disabled={busy} onClick={onArrange}
                    title={pinned ? "Space every copy out again, including the ones you moved" : "Space every copy out again"}>
              Arrange
            </button>
          </>
        )}
      </div>
      {moveMode && (
        <div className="nudge" role="group" aria-label={`Move ${current.name}`}>
          <span className="small">Move {current.name}</span>
          {current.copies > 1 && (
            <>
              <label className="sr-only" htmlFor={`${id}-copy`}>Which copy</label>
              <select id={`${id}-copy`} value={copyIndex} onChange={(e) => setCopy(Number(e.target.value))}>
                {current.positions.map((_, k) => <option key={k} value={k}>copy {k + 1}</option>)}
              </select>
            </>
          )}
          {NUDGES.map(([arrow, word, dx, dy]) => (
            <button key={word} type="button" className="icon" disabled={busy} aria-label={`Move ${word} ${NUDGE_MM} mm`}
                    title={`${word[0].toUpperCase()}${word.slice(1)} ${NUDGE_MM} mm`}
                    onClick={() => onNudge(current.part_id, copyIndex, dx, dy)}>{arrow}</button>
          ))}
          <span className="muted small">or drag a copy on the bed (drag empty space to turn the view).</span>
        </div>
      )}
    </section>
  );
}
