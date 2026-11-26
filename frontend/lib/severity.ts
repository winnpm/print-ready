import type { Severity } from "./types";

export type SeverityIcon = "octagon" | "triangle" | "circle";

export interface SeverityStyle {
  /** Safe for text on white (WCAG AA, 4.5:1 or better) */
  colour: string;
  icon: SeverityIcon;
  word: string;
}

export const SEVERITY: Record<Severity, SeverityStyle> = {
  critical: { colour: "#c92a2a", icon: "octagon", word: "Critical" }, // 5.9:1 on white
  warning: { colour: "#8f5200", icon: "triangle", word: "Warning" }, // 6.4:1 on white
  info: { colour: "#1864ab", icon: "circle", word: "Note" }, // 6.3:1 on white
};

export const SEVERITY_ORDER: Severity[] = ["critical", "warning", "info"];
