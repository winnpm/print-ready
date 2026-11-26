"""A lighter copy of a big mesh for jobs that do not need every triangle (orientation search, slicing)."""
from __future__ import annotations

import fast_simplification
import numpy as np
import trimesh

LITE_FACES = 300_000


def simplified(mesh: trimesh.Trimesh, target_faces: int = LITE_FACES) -> tuple[trimesh.Trimesh, bool]:
    """(mesh, True) reduced to about `target_faces`, or (the same mesh, False) when it is already small enough."""
    n = len(mesh.faces)
    if n <= target_faces:
        return mesh, False
    reduction = 1.0 - target_faces / n
    points, faces = fast_simplification.simplify(
        np.asarray(mesh.vertices, dtype=np.float64), np.asarray(mesh.faces, dtype=np.int64),
        target_reduction=reduction)
    return trimesh.Trimesh(vertices=points, faces=faces, process=True), True
