"use client";
import { Card, StaleNote } from "@/components/Card";
import { duration, grams, metres, money } from "@/lib/format";
import type { Job } from "@/lib/types";

export function EstimateCard({ job, busy, gcodeHref, onSlice, onPreview }: {
  job: Job;
  busy: boolean;
  gcodeHref: string | null;
  onSlice: () => void;
  onPreview: () => void;
}) {
  const est = job.results.estimate;
  const stale = job.stale.includes("estimate");
  const status = busy ? "Slicing…" : !est ? "Not sliced yet" : stale ? "Out of date" : duration(est.time_s);
  return (
    <Card title="Time and plastic" status={status}>
      {!est && (
        <>
          <p className="muted">Slicing turns the part into printer moves with your settings. It gives the real
            print time and how much plastic goes into the part, supports and brim. It takes a few seconds.</p>
          <button type="button" className="primary" onClick={onSlice} disabled={busy}>
            {busy ? "Slicing…" : "Slice and estimate"}
          </button>
        </>
      )}
      {est && stale && <StaleNote what="These numbers are" action="Slice again" onAction={onSlice} busy={busy} />}
      {est && (
        <div className={stale ? "estimate old" : "estimate"} aria-label={stale ? "Out-of-date estimate" : "Estimate"}>
          {est.source === "rough" && (
            <p className="warn-note"><strong>Rough estimate.</strong> {est.rough_reason}</p>
          )}
          <dl className="big-facts">
            <div><dt>Print time</dt><dd>{duration(est.time_s)}</dd></div>
            <div><dt>Plastic</dt><dd>{grams(est.filament_g)}</dd></div>
            <div><dt>Cost</dt><dd>{money(est.cost, est.currency)}</dd></div>
          </dl>
          <dl className="facts">
            <div><dt>In the part</dt><dd>{grams(est.part_g)}</dd></div>
            <div><dt>Supports</dt><dd>{grams(est.support_g)}</dd></div>
            <div><dt>Skirt, brim or raft</dt><dd>{grams(est.adhesion_g)}</dd></div>
            <div><dt>Filament length</dt><dd>{metres(est.filament_mm)}</dd></div>
          </dl>
          {(est.parts?.length ?? 0) > 1 && (
            <table className="part-shares">
              <caption className="small">Each part&apos;s share (all its copies)</caption>
              <thead><tr><th scope="col">Part</th><th scope="col">Time</th><th scope="col">Plastic</th><th scope="col">Cost</th></tr></thead>
              <tbody>
                {est.parts!.map((p) => (
                  <tr key={p.part_id}>
                    <th scope="row">{p.name}{p.copies > 1 ? ` ×${p.copies}` : ""}</th>
                    <td>{duration(p.time_s)}</td><td>{grams(p.filament_g)}</td><td>{money(p.cost, est.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {(est.parts?.length ?? 0) > 1 && (
            <p className="muted small">The plate prints in one go. Shares split its time and plastic by the moves
              each part takes, so they are approximate.</p>
          )}
          {est.simplified && <p className="muted small">Sliced from a simplified copy of this detailed model.</p>}
          <p className="note">{est.note}</p>
          {!stale && est.gcode_available && (
            <div className="row-actions">
              <button type="button" onClick={onPreview}>Show print preview</button>
              {gcodeHref && <a className="button" href={gcodeHref} download>Download G-code</a>}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
