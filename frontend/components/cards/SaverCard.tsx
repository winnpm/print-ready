"use client";
import { Card, StaleNote } from "@/components/Card";
import { duration, grams, money } from "@/lib/format";
import type { Job } from "@/lib/types";

export function SaverCard({ job, busy, onFind, onApply }: {
  job: Job;
  busy: boolean;
  onFind: () => void;
  onApply: () => void;
}) {
  const sv = job.results.saver;
  const stale = job.stale.includes("saver");
  const status = !sv ? "Not checked yet" : stale ? "Out of date" : sv.lean ? "Already lean"
    : `${Math.round(sv.saved_share * 100)}% less plastic`;
  return (
    <Card title="Use less plastic" status={status} defaultOpen={false}>
      {(!sv || stale) && (
        <>
          {stale && sv && <StaleNote what="These savings are" action="Find again" onAction={onFind} busy={busy} />}
          {!sv && (
            <p className="muted">PrintReady can try lighter settings that still suit what the part is for, check that
              they add no problems, and slice both to show exactly what you save.</p>
          )}
          {!sv && (
            <button type="button" className="primary" onClick={onFind} disabled={busy}>
              {busy ? "Working it out…" : "Find savings"}
            </button>
          )}
        </>
      )}
      {sv && !stale && sv.lean && (
        <p className="good-news">These settings are already lean: less than 3% more could be saved without
          weakening the part.</p>
      )}
      {sv && !stale && !sv.lean && sv.proposed && (
        <>
          <dl className="big-facts">
            <div><dt>Plastic saved</dt><dd>{grams(sv.saved_g)}</dd></div>
            <div><dt>Time saved</dt><dd>{duration(sv.saved_s)}</dd></div>
            <div><dt>Cost saved</dt><dd>{money(sv.saved_cost, sv.current.currency ?? "USD")}</dd></div>
          </dl>
          <p className="muted small">{grams(sv.current.filament_g)} now, {grams(sv.proposed.filament_g)} after
            ({Math.round(sv.saved_share * 100)}% less), both from PrusaSlicer.</p>
          <ul className="saver-list">
            {sv.changes.map((c) => <li key={c.setting}>{c.reason}</li>)}
          </ul>
          <button type="button" className="primary" onClick={onApply} disabled={busy}>Use these settings</button>
          <p className="muted small">You can undo this.</p>
        </>
      )}
      {sv && !stale && sv.dropped.length > 0 && (
        <details>
          <summary className="small">Left out because they would add a problem ({sv.dropped.length})</summary>
          <ul className="saver-list">{sv.dropped.map((d) => <li key={d}>{d}</li>)}</ul>
        </details>
      )}
    </Card>
  );
}
