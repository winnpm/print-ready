"""The API contract. `frontend/lib/types.ts` mirrors these types; change both together."""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Units(str, Enum):
    mm = "mm"
    inch = "inch"
    m = "m"
    unknown = "unknown"


class Confidence(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"


class UnitsGuess(BaseModel):
    unit: Units
    scale_to_mm: float = Field(description="Multiply the model by this to get millimetres")
    confidence: Confidence
    reason: str


class MeshStats(BaseModel):
    size: tuple[float, float, float] = Field(description="Bounding box x, y, z in mm")
    volume_mm3: float
    volume_approximate: bool = Field(description="True when the mesh is not watertight")
    area_mm2: float
    triangles: int
    bodies: int


class Severity(str, Enum):
    critical = "critical"   # the print will fail or cannot start
    warning = "warning"     # likely to fail or look bad
    info = "info"           # worth knowing, no action needed


class RiskType(str, Enum):
    build_volume = "build_volume"
    units = "units"
    mesh_errors = "mesh_errors"
    separate_pieces = "separate_pieces"
    sealed_cavity = "sealed_cavity"
    overhang = "overhang"
    bridge = "bridge"
    thin_wall = "thin_wall"
    bed_adhesion = "bed_adhesion"
    tipping = "tipping"
    warping = "warping"
    plate_overlap = "plate_overlap"
    plate_outside = "plate_outside"


MetricValue = float | int | str | bool | None


class Risk(BaseModel):
    id: str = Field("", description="Stable for the same mesh and setup, e.g. 'overhang-2'")
    type: RiskType
    severity: Severity
    title: str
    explanation: str = Field(description="Why it fails, in plain language")
    suggestion: str = Field(description="What to do about it")
    face_indices: list[int] = Field(default_factory=list, description="Faces of the stored mesh to highlight")
    display_face_indices: list[int] | None = Field(
        None, description="The same faces on the viewer's simplified mesh; None when the viewer shows the full mesh")
    location: tuple[float, float, float] | None = Field(None, description="Where it is, mm, in print position")
    metrics: dict[str, MetricValue] = Field(default_factory=dict, description="The measured numbers behind it")
    part_id: str | None = Field(None, description="The part it is on; None for a plate risk (location in plate mm)")


class RiskReport(BaseModel):
    risks: list[Risk]
    summary: str
    settings_hash: str = ""
    not_checked: list[str] = Field(default_factory=list, description="Checks that crashed or ran out of time")


class RepairReport(BaseModel):
    merged_vertices: int = 0
    removed_degenerate_faces: int = 0
    removed_duplicate_faces: int = 0
    fixed_winding: bool = False
    flipped_normals: bool = False
    filled_holes: int = 0
    watertight: bool = True

    @property
    def changed(self) -> bool:
        return bool(
            self.merged_vertices or self.removed_degenerate_faces or self.removed_duplicate_faces
            or self.fixed_winding or self.flipped_normals or self.filled_holes
        )


# =============================================================== spec 03 ===
# Profiles, settings, orientation, recommendation, estimate.

Vec3 = tuple[float, float, float]
Matrix3 = tuple[Vec3, Vec3, Vec3]
IDENTITY: Matrix3 = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))

WarpTendency = Literal["low", "medium", "high"]
INFILL_PATTERNS = ("gyroid", "grid", "rectilinear", "cubic", "honeycomb", "lightning", "adaptivecubic")


class PrinterProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    maker: str = ""
    build_mm: Vec3
    nozzles_mm: list[float] = Field(default_factory=lambda: [0.4])
    default_nozzle_mm: float = 0.4
    max_bed_c: float = 100
    enclosed: bool = False
    hardened_nozzle: bool = False
    typical_speed_mm_s: float = 60
    max_speed_mm_s: float = 150
    max_accel_mm_s2: float = 1500
    custom: bool = False
    filled_in: list[str] = Field(default_factory=list, description="Fields copied from a default for a custom profile")

    @model_validator(mode="after")
    def _check(self) -> "PrinterProfile":
        if min(self.build_mm) <= 0:
            raise ValueError("every build volume side must be greater than 0")
        if self.default_nozzle_mm not in self.nozzles_mm:
            raise ValueError("the default nozzle must be one of the printer's nozzles")
        return self


class MaterialProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    filament_type: str
    density_g_cm3: float = Field(gt=0)
    nozzle_c: float
    bed_c: float
    fan_percent: int = Field(ge=0, le=100)
    max_flow_mm3_s: float = Field(gt=0)
    overhang_limit_deg: float = Field(gt=0, lt=90)
    bridge_limit_mm: float = Field(gt=0)
    warp_tendency: WarpTendency
    softens_c: float
    flexible: bool = False
    outdoor_ok: bool = False
    needs_enclosure: bool = False
    abrasive: bool = False
    ease: int = Field(ge=1, le=5)
    strength: int = Field(ge=1, le=5)
    price_per_kg: float = Field(ge=0)
    custom: bool = False
    filled_in: list[str] = Field(default_factory=list)


class SupportMode(str, Enum):
    off = "off"
    bed_only = "bed_only"
    everywhere = "everywhere"


class Adhesion(str, Enum):
    none = "none"
    skirt = "skirt"
    brim = "brim"
    raft = "raft"


class PrintSettings(BaseModel):
    printer_id: str = "generic_220"
    material_id: str = "pla"
    nozzle_mm: float = 0.4
    layer_mm: float = 0.2
    infill_percent: int = Field(15, ge=0, le=100)
    infill_pattern: str = "gyroid"
    walls: int = Field(2, ge=1, le=10)
    top_layers: int = Field(4, ge=0, le=20)
    bottom_layers: int = Field(3, ge=0, le=20)
    supports: SupportMode = SupportMode.off
    support_angle_deg: float | None = Field(None, gt=0, lt=90, description="None: the material's overhang limit")
    adhesion: Adhesion = Adhesion.skirt
    rotation: Matrix3 = IDENTITY

    @field_validator("infill_pattern")
    @classmethod
    def _pattern(cls, v: str) -> str:
        if v not in INFILL_PATTERNS:
            raise ValueError(f"infill pattern must be one of: {', '.join(INFILL_PATTERNS)}")
        return v

    @model_validator(mode="after")
    def _layer(self) -> "PrintSettings":
        lo, hi = 0.25 * self.nozzle_mm, 0.75 * self.nozzle_mm
        if not lo - 1e-9 <= self.layer_mm <= hi + 1e-9:
            raise ValueError(f"layer height must be between {lo:.2f} and {hi:.2f} mm for a {self.nozzle_mm} mm nozzle")
        return self


Use = Literal["decorative", "everyday", "load_bearing"]
Environment = Literal["indoors", "outdoors", "hot"]
Priority = Literal["speed", "strength", "looks", "save_material"]


class PartContext(BaseModel):
    use: Use | None = None
    environment: Environment | None = None
    priorities: list[Priority] = Field(default_factory=list)
    flexible: bool = Field(False, description="The part has to bend")


class OrientationCandidate(BaseModel):
    rotation: Matrix3
    down: Vec3 = Field(description="The direction in the model that faces the bed")
    support_area_mm2: float
    contact_mm2: float
    height_mm: float
    fits: bool
    score: float
    critical: int = 0
    warnings: int = 0
    reason: str
    current: bool = False


class SettingReason(BaseModel):
    setting: str
    value: str
    reason: str


class MaterialFit(BaseModel):
    material_id: str
    name: str
    score: int
    verdict: Literal["good", "ok", "poor"]
    reason: str
    custom: bool = False


class Recommendation(BaseModel):
    settings: PrintSettings
    reasons: list[SettingReason]
    materials: list[MaterialFit]
    warnings: list[str] = Field(default_factory=list)


ESTIMATE_NOTE = ("Time and filament are PrusaSlicer's estimate with typical speeds for this printer. The slicer you "
                 "print with, its settings, and your printer's firmware can give different numbers, so treat this "
                 "as a guide.")


class PartEstimate(BaseModel):
    part_id: str
    name: str
    copies: int
    time_s: float = Field(description="Share of the plate's time, all copies (approximate)")
    filament_g: float = Field(description="Share of the plate's plastic, all copies, with its share of skirt and supports")
    cost: float


class Estimate(BaseModel):
    source: Literal["slicer", "rough"]
    rough_reason: str | None = None
    time_s: float
    filament_mm: float
    filament_g: float
    part_g: float
    support_g: float
    adhesion_g: float
    cost: float
    currency: str = "USD"
    simplified: bool = False
    note: str = ESTIMATE_NOTE
    settings_hash: str = ""
    gcode_available: bool = False
    parts: list[PartEstimate] = Field(default_factory=list, description="Per part, when the plate has several")
