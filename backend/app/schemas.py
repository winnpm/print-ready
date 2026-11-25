"""The API contract. `frontend/lib/types.ts` mirrors these types; change both together."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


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


MetricValue = float | int | str | bool | None


class Risk(BaseModel):
    id: str = Field("", description="Stable for the same mesh and setup, e.g. 'overhang-2'")
    type: RiskType
    severity: Severity
    title: str
    explanation: str = Field(description="Why it fails, in plain language")
    suggestion: str = Field(description="What to do about it")
    face_indices: list[int] = Field(default_factory=list, description="Faces of the stored mesh to highlight")
    location: tuple[float, float, float] | None = Field(None, description="Where it is, mm, in print position")
    metrics: dict[str, MetricValue] = Field(default_factory=dict, description="The measured numbers behind it")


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
