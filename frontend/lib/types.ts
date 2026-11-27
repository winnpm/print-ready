// Mirrors backend/app/schemas.py. The two files describe the same JSON and change together.
// Tuples are fixed-length. Fields with a Pydantic default are optional here; `X | None` is `| null`.

export type Units = "mm" | "inch" | "m" | "unknown";
export type Confidence = "high" | "medium" | "low";

export interface UnitsGuess {
  unit: Units;
  /** Multiply the model by this to get millimetres */
  scale_to_mm: number;
  confidence: Confidence;
  reason: string;
}

export interface MeshStats {
  /** Bounding box x, y, z in mm */
  size: [number, number, number];
  volume_mm3: number;
  /** True when the mesh is not watertight */
  volume_approximate: boolean;
  area_mm2: number;
  triangles: number;
  bodies: number;
}

export type Severity = "critical" | "warning" | "info";

export type RiskType =
  | "build_volume"
  | "units"
  | "mesh_errors"
  | "separate_pieces"
  | "sealed_cavity"
  | "overhang"
  | "bridge"
  | "thin_wall"
  | "bed_adhesion"
  | "tipping"
  | "warping"
  | "plate_overlap"
  | "plate_outside";

export type MetricValue = number | string | boolean | null;

export interface Risk {
  /** Stable for the same mesh and setup, e.g. 'overhang-2'. Default "" */
  id?: string;
  type: RiskType;
  severity: Severity;
  title: string;
  /** Why it fails, in plain language */
  explanation: string;
  /** What to do about it */
  suggestion: string;
  /** Faces of the stored mesh to highlight. Default [] */
  face_indices?: number[];
  /** The same faces on the viewer's simplified mesh; null when the viewer shows the full mesh. Default null */
  display_face_indices?: number[] | null;
  /** Where it is, mm, in print position. Default null */
  location?: [number, number, number] | null;
  /** The measured numbers behind it. Default {} */
  metrics?: Record<string, MetricValue>;
  /** The part it is on; null for a plate risk (location in plate mm). Default null */
  part_id?: string | null;
}

export interface RiskReport {
  risks: Risk[];
  summary: string;
  /** Default "" */
  settings_hash?: string;
  /** Checks that crashed or ran out of time. Default [] */
  not_checked?: string[];
}

export interface RepairReport {
  merged_vertices?: number;
  removed_degenerate_faces?: number;
  removed_duplicate_faces?: number;
  fixed_winding?: boolean;
  flipped_normals?: boolean;
  filled_holes?: number;
  /** Default true */
  watertight?: boolean;
}

// ---- spec 03: profiles, settings, orientation, recommendation, estimate ----

export type Vec3 = [number, number, number];
/** Three rows of three numbers, row-major */
export type Matrix3 = [Vec3, Vec3, Vec3];
export const IDENTITY: Matrix3 = [
  [1, 0, 0],
  [0, 1, 0],
  [0, 0, 1],
];

export type WarpTendency = "low" | "medium" | "high";
export const INFILL_PATTERNS = [
  "gyroid",
  "grid",
  "rectilinear",
  "cubic",
  "honeycomb",
  "lightning",
  "adaptivecubic",
] as const;
export type InfillPattern = (typeof INFILL_PATTERNS)[number];

export interface PrinterProfile {
  id: string;
  name: string;
  /** Default "" */
  maker?: string;
  build_mm: Vec3;
  /** Default [0.4] */
  nozzles_mm?: number[];
  /** Default 0.4 */
  default_nozzle_mm?: number;
  /** Default 100 */
  max_bed_c?: number;
  /** Default false */
  enclosed?: boolean;
  /** Default false */
  hardened_nozzle?: boolean;
  /** Default 60 */
  typical_speed_mm_s?: number;
  /** Default 150 */
  max_speed_mm_s?: number;
  /** Default 1500 */
  max_accel_mm_s2?: number;
  /** Default false */
  custom?: boolean;
  /** Fields copied from a default for a custom profile. Default [] */
  filled_in?: string[];
}

export interface MaterialProfile {
  id: string;
  name: string;
  filament_type: string;
  density_g_cm3: number;
  nozzle_c: number;
  bed_c: number;
  /** 0 to 100 */
  fan_percent: number;
  max_flow_mm3_s: number;
  /** Above 0, below 90 */
  overhang_limit_deg: number;
  bridge_limit_mm: number;
  warp_tendency: WarpTendency;
  softens_c: number;
  /** Default false */
  flexible?: boolean;
  /** Default false */
  outdoor_ok?: boolean;
  /** Default false */
  needs_enclosure?: boolean;
  /** Default false */
  abrasive?: boolean;
  /** 1 to 5 */
  ease: number;
  /** 1 to 5 */
  strength: number;
  price_per_kg: number;
  /** Default false */
  custom?: boolean;
  /** Default [] */
  filled_in?: string[];
}

export type SupportMode = "off" | "bed_only" | "everywhere";
export type Adhesion = "none" | "skirt" | "brim" | "raft";

export interface PrintSettings {
  /** Default "generic_220" */
  printer_id?: string;
  /** Default "pla" */
  material_id?: string;
  /** Default 0.4 */
  nozzle_mm?: number;
  /** Default 0.2. Must be 0.25 to 0.75 times the nozzle */
  layer_mm?: number;
  /** 0 to 100. Default 15 */
  infill_percent?: number;
  /** One of INFILL_PATTERNS. Default "gyroid" */
  infill_pattern?: InfillPattern;
  /** 1 to 10. Default 2 */
  walls?: number;
  /** 0 to 20. Default 4 */
  top_layers?: number;
  /** 0 to 20. Default 3 */
  bottom_layers?: number;
  /** Default "off" */
  supports?: SupportMode;
  /** Above 0, below 90. null means the material's overhang limit. Default null */
  support_angle_deg?: number | null;
  /** Default "skirt" */
  adhesion?: Adhesion;
  /** Default identity */
  rotation?: Matrix3;
}

export type Use = "decorative" | "everyday" | "load_bearing";
export type Environment = "indoors" | "outdoors" | "hot";
export type Priority = "speed" | "strength" | "looks" | "save_material";

export interface PartContext {
  use?: Use | null;
  environment?: Environment | null;
  /** Default [] */
  priorities?: Priority[];
  /** The part has to bend. Default false */
  flexible?: boolean;
}

export interface OrientationCandidate {
  rotation: Matrix3;
  /** The direction in the model that faces the bed */
  down: Vec3;
  support_area_mm2: number;
  contact_mm2: number;
  height_mm: number;
  fits: boolean;
  score: number;
  /** Default 0 */
  critical?: number;
  /** Default 0 */
  warnings?: number;
  reason: string;
  /** Default false */
  current?: boolean;
}

export interface SettingReason {
  setting: string;
  value: string;
  reason: string;
}

export interface MaterialFit {
  material_id: string;
  name: string;
  score: number;
  verdict: "good" | "ok" | "poor";
  reason: string;
  /** Default false */
  custom?: boolean;
}

export interface Recommendation {
  settings: PrintSettings;
  reasons: SettingReason[];
  materials: MaterialFit[];
  /** Default [] */
  warnings?: string[];
}

export const ESTIMATE_NOTE =
  "Time and filament are PrusaSlicer's estimate with typical speeds for this printer. The slicer you " +
  "print with, its settings, and your printer's firmware can give different numbers, so treat this " +
  "as a guide.";

export interface PartEstimate {
  part_id: string;
  name: string;
  copies: number;
  /** Share of the plate's time, all copies (approximate) */
  time_s: number;
  /** Share of the plate's plastic, all copies, with its share of skirt and supports */
  filament_g: number;
  cost: number;
}

export interface Estimate {
  source: "slicer" | "rough";
  /** Default null */
  rough_reason?: string | null;
  time_s: number;
  filament_mm: number;
  filament_g: number;
  part_g: number;
  support_g: number;
  adhesion_g: number;
  cost: number;
  /** Default "USD" */
  currency?: string;
  /** Default false */
  simplified?: boolean;
  /** Default ESTIMATE_NOTE */
  note?: string;
  /** Default "" */
  settings_hash?: string;
  /** Default false */
  gcode_available?: boolean;
  /** Per part, when the plate has several. Default [] */
  parts?: PartEstimate[];
}

// ------------------------------------------------- jobs (backend/app/jobs.py) ---
// The API always sends every field, so these use the filled-in forms of the types above.

export type Full<T> = { [K in keyof T]-?: Exclude<T[K], undefined> };

export interface Savings {
  settings_hash: string;
  proposed_hash: string;
  changes: { setting: string; value: string | number; reason: string }[];
  /** Changes left out because they added a risk */
  dropped: string[];
  current: Full<Estimate>;
  proposed: Full<Estimate> | null;
  saved_g: number;
  saved_share: number;
  saved_s: number;
  saved_cost: number;
  /** Less than 3% to save */
  lean: boolean;
}

export interface Results {
  risks: (Omit<Full<RiskReport>, "risks"> & { risks: Full<Risk>[] }) | null;
  orientations: OrientationCandidate[] | null;
  orientations_key: string;
  recommendation: Recommendation | null;
  recommendation_hash: string;
  estimate: Full<Estimate> | null;
  toolpath_hash: string;
  saver: Savings | null;
}

export interface Readiness {
  model_ok: boolean;
  risks_checked: boolean;
  critical: number;
  warnings: number;
  settings_reviewed: boolean;
  estimate_fresh: boolean;
  ready: boolean;
}

export type ResultName = "risks" | "orientations" | "recommendation" | "estimate" | "toolpath" | "saver";

/** One model on the plate (backend/app/jobs.py Part) */
export interface Part {
  /** 'p0' is the first model; others are p1, p2, ... */
  part_id: string;
  name: string;
  filename: string;
  source_format: string;
  stats: MeshStats;
  units: UnitsGuess;
  repair: RepairReport;
  model_key: string;
  view_simplified: boolean;
  rotation: Matrix3;
  copies: number;
  /** Each copy's centre as an offset from the bed centre, mm */
  positions: [number, number][];
  /** Copies moved by hand keep their spot */
  pinned: boolean[];
}

export const MAX_PARTS = 12;
export const MAX_COPIES = 50;

export interface Job {
  job_id: string;
  workspace_id: string;
  name: string;
  filename: string;
  source_format: string;
  created: number;
  updated: number;
  version: number;
  stats: MeshStats;
  units: UnitsGuess;
  repair: RepairReport;
  model_key: string;
  view_simplified: boolean;
  settings: Full<PrintSettings>;
  settings_hash: string;
  orientation_key: string;
  context: Full<PartContext>;
  settings_reviewed: boolean;
  material_chosen: boolean;
  results: Results;
  /** Newest last; what each change was and the setup before it */
  undo: { n: number; label: string; state: Record<string, unknown>; meshes: string[] }[];
  /** What the next undo takes back, or null */
  undo_label: string | null;
  /** Every part on the plate; the top-level model fields mirror the selected one */
  parts: Part[];
  /** The part the Orientation card, the cut tool and scaling act on */
  selected: string;
  /** Number for the next part id */
  next_part: number;
  /** Results computed for other settings: kept, but not current */
  stale: ResultName[];
  readiness: Readiness;
}

/** A row of GET /api/jobs */
export interface JobSummary {
  job_id: string;
  name: string;
  created: number;
  updated: number;
  filename: string;
  size: [number, number, number];
  worst: "critical" | "warning" | "ok" | "unchecked";
  ready: boolean;
  /** Missing on rows saved before plates */
  parts?: number;
  copies?: number;
}

export interface WorkspaceInfo {
  workspace_id: string;
  currency: string;
  prices: Record<string, number>;
}

export interface Profiles {
  printers: Full<PrinterProfile>[];
  materials: Full<MaterialProfile>[];
  currency: string;
}

export interface Sample {
  file: string;
  label: string;
}
