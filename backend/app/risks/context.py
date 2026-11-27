"""What a check gets: the placed mesh, the print setup, and helpers computed once and shared."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Any

import numpy as np
import shapely
import trimesh
from scipy.spatial import ConvexHull, QhullError

from ..schemas import RepairReport, Risk, RiskType, Severity, UnitsGuess
from .regions import connected_regions, shadow

WARP_LIMITS_MM = {"low": 180.0, "medium": 120.0, "high": 60.0}


@dataclass(frozen=True)
class PrintSetup:
    """The numbers the checks need. Spec 03 fills these from printer and material profiles."""
    bed_mm: tuple[float, float, float] = (256.0, 256.0, 256.0)
    nozzle_mm: float = 0.4
    layer_mm: float = 0.2
    overhang_limit_deg: float = 45.0
    bridge_limit_mm: float = 10.0
    warp_tendency: str = "low"
    supports: str = "off"   # "off", "bed_only" or "everywhere"

    @property
    def line_width_mm(self) -> float:
        return self.nozzle_mm

    @property
    def warp_limit_mm(self) -> float:
        return WARP_LIMITS_MM.get(self.warp_tendency, WARP_LIMITS_MM["medium"])


def new_risk(type: RiskType, severity: Severity, title: str, explanation: str, suggestion: str,
             faces: np.ndarray | list[int] | None = None, location: tuple[float, float, float] | None = None,
             **metrics: Any) -> Risk:
    clean = {k: (round(float(v), 3) if isinstance(v, (float, np.floating)) else
                 int(v) if isinstance(v, (np.integer,)) else v) for k, v in metrics.items()}
    return Risk(type=type, severity=severity, title=title, explanation=explanation, suggestion=suggestion,
                face_indices=[] if faces is None else sorted(int(f) for f in faces),
                location=location, metrics=clean)


class CheckContext:
    def __init__(self, placed: trimesh.Trimesh, setup: PrintSetup | None = None,
                 units_guess: UnitsGuess | None = None, repair_report: RepairReport | None = None):
        self.mesh = placed
        self.setup = setup or PrintSetup()
        self.units_guess = units_guess
        self.repair_report = repair_report

    # ------------------------------------------------------------ per face ---
    @cached_property
    def normals(self) -> np.ndarray:
        return np.asarray(self.mesh.face_normals)

    @cached_property
    def areas(self) -> np.ndarray:
        return np.asarray(self.mesh.area_faces)

    @cached_property
    def centroids(self) -> np.ndarray:
        return np.asarray(self.mesh.triangles_center)

    @cached_property
    def face_max_z(self) -> np.ndarray:
        return self.mesh.triangles[:, :, 2].max(axis=1)

    @cached_property
    def overhang_deg(self) -> np.ndarray:
        """How far each face leans out past vertical: 0 for a wall, 90 for a flat underside, negative facing up."""
        return np.degrees(np.arcsin(np.clip(-self.normals[:, 2], -1.0, 1.0)))

    @cached_property
    def above_bed(self) -> np.ndarray:
        """Faces whose centre is more than one layer above the bed."""
        return self.centroids[:, 2] > self.setup.layer_mm

    # ------------------------------------------------------------ the bed ---
    @cached_property
    def footprint_faces(self) -> np.ndarray:
        """Down-facing faces lying within half a layer of the bed: what the first layer touches."""
        mask = (self.normals[:, 2] < -0.5) & (self.face_max_z <= self.setup.layer_mm / 2)
        return np.flatnonzero(mask)

    @cached_property
    def footprint(self) -> shapely.Geometry:
        return shadow(self.mesh, self.footprint_faces)

    @cached_property
    def footprint_hull(self) -> shapely.Geometry:
        return self.footprint.convex_hull

    @cached_property
    def shadow_area(self) -> float:
        """Area of the part's outline seen from above (its convex hull: a cheap upper bound)."""
        xy = np.asarray(self.mesh.vertices)[:, :2]
        try:
            return float(ConvexHull(xy).volume)  # in 2-D, "volume" is the area
        except (QhullError, ValueError):
            return 0.0

    @cached_property
    def centre_of_mass(self) -> np.ndarray:
        m = self.mesh
        if m.is_watertight and m.volume > 0:
            return np.asarray(m.center_mass)
        total = self.areas.sum()
        if total <= 0:
            return np.asarray(m.centroid)
        return (self.centroids * self.areas[:, None]).sum(axis=0) / total

    # ------------------------------------------------------------- bodies ---
    @cached_property
    def body_faces(self) -> list[np.ndarray]:
        return connected_regions(self.mesh, np.ones(len(self.mesh.faces), dtype=bool))

    @cached_property
    def bodies(self) -> list[trimesh.Trimesh]:
        return [self.mesh.submesh([faces], append=True, repair=False) for faces in self.body_faces]

    @cached_property
    def container_of(self) -> list[int | None]:
        """For each body, the index of the body it lies wholly inside, or None."""
        bodies = self.bodies
        out: list[int | None] = [None] * len(bodies)
        if len(bodies) < 2:
            return out
        rng = np.random.default_rng(0)
        for i, inner in enumerate(bodies):
            lo, hi = inner.bounds
            for j, outer in enumerate(bodies):
                if i == j or not outer.is_watertight or outer.volume <= 0:
                    continue
                olo, ohi = outer.bounds
                if np.any(lo < olo) or np.any(hi > ohi):
                    continue
                verts = np.asarray(inner.vertices)
                pick = verts if len(verts) <= 64 else verts[rng.choice(len(verts), 64, replace=False)]
                if bool(np.all(outer.contains(pick))):
                    out[i] = j
                    break
        return out
