import type { Severity } from "./types";

export type SeverityIcon = "octagon" | "triangle" | "circle";

export interface SeverityStyle {
  /** Safe for text on the dark panel #1d1628 (WCAG AA, 4.5:1 or better) */
  colour: string;
  icon: SeverityIcon;
  word: string;
}

export const SEVERITY: Record<Severity, SeverityStyle> = {
  critical: { colour: "#ff6b6b", icon: "octagon", word: "Critical" }, // 6.3:1
  warning: { colour: "#ffd43b", icon: "triangle", word: "Warning" }, // 12.3:1; yellow, so it never reads as the orange accent
  info: { colour: "#74c0fc", icon: "circle", word: "Note" }, // 8.9:1
};

export const SEVERITY_ORDER: Severity[] = ["critical", "warning", "info"];
