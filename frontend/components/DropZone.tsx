"use client";
// The empty screen: drop a model, pick one, or try a sample with one click.
import { useRef, useState, type DragEvent } from "react";

import type { Sample } from "@/lib/types";

const ACCEPT = ".stl,.3mf,.obj,.step,.stp";

export function DropZone({ samples, maxMb, maxTriangles, busy, progress, error, onFile, onSample }: {
  samples: Sample[];
  /** The server's upload limit; null until known */
  maxMb: number | null;
  /** The server's triangle cap; 0 or null for none */
  maxTriangles?: number | null;
  busy: string | null;
  progress: number | null;
  error: string | null;
  onFile: (file: File) => void;
  onSample: (file: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file && !busy) onFile(file);
  };
  return (
    <div className={`dropzone${over ? " over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }}
         onDragLeave={() => setOver(false)} onDrop={drop}>
      <h2>Will it print?</h2>
      <p>Drop a 3D model here to find out what could go wrong, how to print it, and how long it takes.</p>
      <p className="muted">
        STL, 3MF, OBJ or STEP{maxMb ? `, up to ${maxMb} MB` : ""}
        {maxTriangles ? ` and ${maxTriangles.toLocaleString("en-US")} triangles` : ""}.
      </p>
      <input ref={input} type="file" accept={ACCEPT} hidden aria-hidden="true" tabIndex={-1}
             onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = ""; }} />
      <button type="button" className="primary big" onClick={() => input.current?.click()} disabled={!!busy}>
        Choose a file
      </button>
      <div aria-live="polite" className="progress-line">
        {busy && (
          <>
            <span>{busy}</span>
            {progress !== null && <progress max={1} value={progress} aria-label="Upload progress" />}
          </>
        )}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {samples.length > 0 && (
        <div className="samples">
          <h3>Or try a sample</h3>
          <ul>
            {samples.map((s) => (
              <li key={s.file}>
                <button type="button" onClick={() => onSample(s.file)} disabled={!!busy}>{s.label}</button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
