"use client";
import { useId, useState, type ReactNode } from "react";

/** A right-hand card: a heading button that opens and closes it, a short status, and the body. */
export function Card({ title, status, children, defaultOpen = true }: {
  title: string;
  status?: ReactNode;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return (
    <section className="card" aria-labelledby={`${id}-h`}>
      <h2 className="card-head" id={`${id}-h`}>
        <button type="button" aria-expanded={open} aria-controls={`${id}-b`} onClick={() => setOpen(!open)}>
          <span className="card-title">{title}</span>
          {status && <span className="card-status">{status}</span>}
          <span className="card-chevron" aria-hidden="true">{open ? "▾" : "▸"}</span>
        </button>
      </h2>
      <div className="card-body" id={`${id}-b`} hidden={!open}>
        {children}
      </div>
    </section>
  );
}

/** A note that a result was computed for older settings, with the action that brings it up to date. */
export function StaleNote({ what, action, onAction, busy, why = "the settings changed since." }: {
  what: string;
  action: string;
  onAction: () => void;
  busy?: boolean;
  why?: string;
}) {
  return (
    <div className="stale" role="status">
      <span>{what} out of date{why ? `: ${why}` : "."}</span>
      <button type="button" className="link" onClick={onAction} disabled={busy}>{action}</button>
    </div>
  );
}
