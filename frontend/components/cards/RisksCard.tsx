"use client";
import type { ReactNode } from "react";

import { Card, StaleNote } from "@/components/Card";
import { SeverityIcon, SeverityLabel } from "@/components/SeverityIcon";
import { size } from "@/lib/format";
import type { Job, Risk } from "@/lib/types";

export function RisksCard({ job, selectedId, onSelect, onRecheck, onScale, busy }: {
  job: Job;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onRecheck: () => void;
  onScale: (factor: number) => void;
  busy: boolean;
}) {
  const report = job.results.risks;
  const stale = job.stale.includes("risks");
  const risks = report?.risks ?? [];
  const units = job.units;
  const canScale = units.unit === "inch" || units.unit === "m";
  return (
    <Card title="What could go wrong" status={report ? report.summary : "Not checked yet"}>
      {stale && <StaleNote what="This check is" action="Check again" onAction={onRecheck} busy={busy} />}
      {!report && (
        <button type="button" className="primary" onClick={onRecheck} disabled={busy}>Check for problems</button>
      )}
      {report && risks.length === 0 && <p className="good-news">No problems found for this printer and material.</p>}
      {report && report.not_checked.length > 0 && (
        <p className="warn-note">Not checked: {report.not_checked.join(", ")}. Treat the list as incomplete.</p>
      )}
      <ul className="risk-list">
        {risks.map((r) => (
          <RiskItem key={r.id} risk={r} selected={r.id === selectedId}
                    onToggle={() => onSelect(r.id === selectedId ? null : r.id)}>
            {r.type === "units" && canScale && (
              <button type="button" className="primary" disabled={busy}
                      onClick={() => onScale(units.scale_to_mm)}>
                Scale to millimetres ({size(job.stats.size.map((v) => v * units.scale_to_mm))})
              </button>
            )}
          </RiskItem>
        ))}
      </ul>
    </Card>
  );
}

function RiskItem({ risk, selected, onToggle, children }: {
  risk: Risk;
  selected: boolean;
  onToggle: () => void;
  children?: ReactNode;
}) {
  return (
    <li className={`risk sev-${risk.severity}${selected ? " selected" : ""}`}>
      <button type="button" className="risk-head" aria-expanded={selected} onClick={onToggle}
              aria-label={`${risk.title}. ${selected ? "Hide details" : "Show on the part"}`}>
        <SeverityIcon severity={risk.severity} />
        <span className="risk-title">{risk.title}</span>
        <SeverityLabel severity={risk.severity} />
      </button>
      {selected && (
        <div className="risk-body">
          <p>{risk.explanation}</p>
          <p><strong>What to do: </strong>{risk.suggestion}</p>
          {children}
        </div>
      )}
    </li>
  );
}
