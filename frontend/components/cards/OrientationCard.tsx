"use client";
import { Card, StaleNote } from "@/components/Card";
import { area } from "@/lib/format";
import type { OrientationCandidate } from "@/lib/types";

export function OrientationCard({ candidates, stale, busy, onFind, onUse }: {
  candidates: OrientationCandidate[] | null;
  stale: boolean;
  busy: boolean;
  onFind: () => void;
  onUse: (c: OrientationCandidate) => void;
}) {
  const status = candidates ? `${candidates.length} suggestions` : "Not checked yet";
  return (
    <Card title="Which way up" status={status} defaultOpen={false}>
      {!candidates && (
        <>
          <p className="muted">PrintReady can try the likely ways to stand the part on the bed and rank them by
            how much support they need, how tall they are, and how much sits on the bed.</p>
          <button type="button" className="primary" onClick={onFind} disabled={busy}>
            {busy ? "Trying orientations…" : "Find the best way up"}
          </button>
        </>
      )}
      {candidates && stale && <StaleNote what="These suggestions are" action="Find again" onAction={onFind} busy={busy} />}
      {candidates && (
        <ol className="orient-list">
          {candidates.map((c, i) => (
            <li key={i} className={c.current ? "orient current" : "orient"}>
              <div className="orient-head">
                <strong>{i === 0 ? "Best" : `Option ${i + 1}`}</strong>
                {c.current && <span className="tag">Current</span>}
                {!c.fits && <span className="tag bad">Does not fit</span>}
              </div>
              <p>{c.reason}</p>
              <dl className="facts">
                <div><dt>Needs support</dt><dd>{area(c.support_area_mm2)}</dd></div>
                <div><dt>Height</dt><dd>{c.height_mm.toFixed(1)} mm</dd></div>
                <div><dt>On the bed</dt><dd>{area(c.contact_mm2)}</dd></div>
                <div><dt>Problems</dt><dd>{c.critical ?? 0} critical, {c.warnings ?? 0} warnings</dd></div>
              </dl>
              {!c.current && (
                <button type="button" onClick={() => onUse(c)} disabled={busy || !c.fits}>Use this way up</button>
              )}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
