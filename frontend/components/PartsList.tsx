"use client";
import { useState } from "react";

import { SeverityIcon } from "@/components/SeverityIcon";
import type { JobSummary } from "@/lib/types";

const WORST_WORD = { critical: "Has critical problems", warning: "Has warnings", ok: "No problems", unchecked: "Not checked" };

export function PartsList({ jobs, currentId, onOpen, onNew, onRename, onDelete }: {
  jobs: JobSummary[];
  currentId: string | null;
  onOpen: (id: string) => void;
  onNew: () => void;
  onRename: (id: string, name: string) => void;
  onDelete: (id: string) => void;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  return (
    <nav className="parts" aria-label="My parts">
      <div className="parts-head">
        <h2>My parts</h2>
        <button type="button" className="primary" onClick={onNew}>+ New part</button>
      </div>
      {jobs.length === 0 && <p className="muted small">Parts you check appear here. They stay in this browser.</p>}
      <ul>
        {jobs.map((j) => (
          <li key={j.job_id} className={j.job_id === currentId ? "part current" : "part"}>
            {editing === j.job_id ? (
              <form onSubmit={(e) => {
                e.preventDefault();
                const name = String(new FormData(e.currentTarget).get("name") ?? "").trim();
                if (name) onRename(j.job_id, name);
                setEditing(null);
              }}>
                <label className="sr-only" htmlFor={`rename-${j.job_id}`}>New name</label>
                <input id={`rename-${j.job_id}`} name="name" defaultValue={j.name} autoFocus maxLength={80}
                       onBlur={() => setEditing(null)} onKeyDown={(e) => e.key === "Escape" && setEditing(null)} />
              </form>
            ) : (
              <button type="button" className="part-open" onClick={() => onOpen(j.job_id)}
                      aria-current={j.job_id === currentId ? "true" : undefined}>
                {j.worst === "critical" || j.worst === "warning" ? <SeverityIcon severity={j.worst} />
                  : <span className={`dot ${j.worst}`} aria-hidden="true" />}
                <span className="part-name">{j.name}</span>
                {(j.parts ?? 1) > 1 && <span className="tag" title="Parts on this plate">{j.parts} parts</span>}
                <span className="sr-only">, {WORST_WORD[j.worst]}{j.ready ? ", ready to print" : ""}</span>
                {j.ready && <span className="tag ok" aria-hidden="true">Ready</span>}
              </button>
            )}
            <div className="part-actions">
              <button type="button" className="icon" onClick={() => setEditing(j.job_id)} aria-label={`Rename ${j.name}`}>✎</button>
              <button type="button" className="icon" aria-label={`Delete ${j.name}`}
                      onClick={() => { if (window.confirm(`Delete "${j.name}"? This cannot be undone.`)) onDelete(j.job_id); }}>
                🗑
              </button>
            </div>
          </li>
        ))}
      </ul>
    </nav>
  );
}
