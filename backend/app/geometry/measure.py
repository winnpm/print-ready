"""Measure a mesh and guess what units its coordinates are in."""
from __future__ import annotations

import numpy as np
import trimesh
from trimesh import graph

from ..schemas import Confidence, MeshStats, Units, UnitsGuess

MM_MIN = 5.0     # largest side at or above this is taken as millimetres
MM_MAX = 400.0   # above this the part is larger than most desktop printers
INCH_MIN = 0.5   # largest side from here up to MM_MIN looks like inches
INCH_TO_MM = 25.4
M_TO_MM = 1000.0


def measure(mesh: trimesh.Trimesh) -> MeshStats:
    size = tuple(float(v) for v in mesh.extents)
    watertight = bool(mesh.is_watertight)
    return MeshStats(
        size=size,  # type: ignore[arg-type]
        volume_mm3=abs(float(mesh.volume)),
        volume_approximate=not watertight,
        area_mm2=float(mesh.area),
        triangles=int(len(mesh.faces)),
        bodies=count_bodies(mesh),
    )


def count_bodies(mesh: trimesh.Trimesh) -> int:
    """Separate pieces: connected groups of faces that share an edge."""
    n = len(mesh.faces)
    if n == 0:
        return 0
    components = graph.connected_components(mesh.face_adjacency, nodes=np.arange(n))
    return len(components)


def guess_units(size: tuple[float, float, float], units_known: bool = False) -> UnitsGuess:
    """A hint about the model's units from its largest side. It never rescales anything."""
    if units_known:
        return UnitsGuess(unit=Units.mm, scale_to_mm=1.0, confidence=Confidence.high,
                          reason="The file states its units, so it is read in millimetres.")
    longest = float(max(size)) if size else 0.0
    if longest <= 0:
        return UnitsGuess(unit=Units.unknown, scale_to_mm=1.0, confidence=Confidence.low,
                          reason="The model has no size, so the units cannot be guessed.")
    if MM_MIN <= longest <= MM_MAX:
        return UnitsGuess(unit=Units.mm, scale_to_mm=1.0, confidence=Confidence.high,
                          reason=f"The longest side is {longest:.1f}, a normal size for a part in millimetres.")
    if longest < INCH_MIN:
        return UnitsGuess(
            unit=Units.m, scale_to_mm=M_TO_MM, confidence=Confidence.medium,
            reason=f"The longest side is only {longest:.3g}. If this was designed in metres, "
                   f"it is really {longest * M_TO_MM:.0f} mm.")
    if longest < MM_MIN:
        return UnitsGuess(
            unit=Units.inch, scale_to_mm=INCH_TO_MM, confidence=Confidence.medium,
            reason=f"The longest side is {longest:.3g}. If this was designed in inches, it is really "
                   f"{longest * INCH_TO_MM:.0f} mm. A tiny part in millimetres is also possible.")
    return UnitsGuess(
        unit=Units.mm, scale_to_mm=1.0, confidence=Confidence.low,
        reason=f"The longest side is {longest:.0f}, larger than most desktop printers ({MM_MAX:.0f} mm). "
               "It may be correct, or the file may use a smaller unit than you expect.")
