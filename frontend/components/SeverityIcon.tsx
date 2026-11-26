import { SEVERITY } from "@/lib/severity";
import type { Severity } from "@/lib/types";

/** Severity shown by shape and word as well as colour (never colour alone). */
export function SeverityIcon({ severity, size = 14 }: { severity: Severity; size?: number }) {
  const { colour, icon } = SEVERITY[severity];
  const shape =
    icon === "octagon" ? <polygon points="5,1 11,1 15,5 15,11 11,15 5,15 1,11 1,5" /> :
    icon === "triangle" ? <polygon points="8,1 15,15 1,15" /> :
    <circle cx="8" cy="8" r="7" />;
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden="true" className="sev-icon" fill={colour}>
      {shape}
    </svg>
  );
}

export function SeverityLabel({ severity }: { severity: Severity }) {
  const { colour, word } = SEVERITY[severity];
  return (
    <span className="sev-label" style={{ color: colour }}>
      <SeverityIcon severity={severity} />
      {word}
    </span>
  );
}
