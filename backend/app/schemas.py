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
