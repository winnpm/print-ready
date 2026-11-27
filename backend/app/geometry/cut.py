"""Cut a part with a flat plane, chosen in print position, into two closed pieces."""
from __future__ import annotations

from dataclasses import dataclass

import manifold3d
import numpy as np
import trimesh

from .errors import GeometryError
from .transform import check_rotation, placed

AXES = {"x": 0, "y": 1, "z": 2}


class BadCut(GeometryError):
    pass


@dataclass
class CutPieces:
    lower: trimesh.Trimesh      # the side with smaller coordinates on the axis (left, front or bottom)
    upper: trimesh.Trimesh
    normal: np.ndarray          # the plane's normal in the model frame, pointing from lower to upper
    cut_area_mm2: float


def plane_range(mesh: trimesh.Trimesh, rotation: object, axis: str) -> tuple[float, float]:
    """The coordinates the plane can take on `axis`, in print position."""
    lo, hi = placed(mesh, rotation).bounds
    a = AXES[axis]
    return float(lo[a]), float(hi[a])


def _to_manifold(mesh: trimesh.Trimesh) -> manifold3d.Manifold:
    return manifold3d.Manifold(mesh=manifold3d.Mesh(
        vert_properties=np.asarray(mesh.vertices, dtype=np.float32), tri_verts=np.asarray(mesh.faces, dtype=np.uint32)))


def _to_trimesh(m: manifold3d.Manifold) -> trimesh.Trimesh:
    out = m.to_mesh()
    # Manifold's output is already a closed, shared-vertex mesh. Processing it again (merging close vertices,
    # dropping slivers) can open holes where the plane passes exactly through existing vertices.
    return trimesh.Trimesh(vertices=np.asarray(out.vert_properties)[:, :3], faces=np.asarray(out.tri_verts),
                           process=False)


def cut(mesh: trimesh.Trimesh, rotation: object, axis: str, position_mm: float) -> CutPieces:
    """Cut the stored mesh with the plane `axis = position_mm` of the part in print position."""
    if axis not in AXES:
        raise BadCut("Cut along x (width), y (depth) or z (height).")
    r = check_rotation(rotation)
    lo, hi = plane_range(mesh, r, axis)
    margin = 0.05
    if not lo + margin < position_mm < hi - margin:
        raise BadCut(f"The plane does not cut through the part. Choose a position between {lo + margin:.1f} and "
                     f"{hi - margin:.1f} mm.")
    a = AXES[axis]
    # Print position: p = R (v - c) + t. So e_a . p = s  <=>  (R^T e_a) . v = s - t_a + (R^T e_a) . c
    c = np.asarray(mesh.centroid)
    v0 = np.asarray(mesh.vertices[0])
    t = np.asarray(placed(mesh, r).vertices[0]) - r @ (v0 - c)
    normal = r[a].copy()  # R^T e_a is row a of R
    offset = float(position_mm - t[a] + normal @ c)
    if not mesh.is_watertight:
        raise BadCut("This model has holes, so it cannot be cut cleanly. Repair it first.")
    upper_m, lower_m = _to_manifold(mesh).split_by_plane(tuple(float(x) for x in normal), offset)
    if upper_m.is_empty() or lower_m.is_empty():
        raise BadCut("The plane does not cut through the part.")
    lower, upper = _to_trimesh(lower_m), _to_trimesh(upper_m)
    on_plane = np.abs(lower.triangles_center @ normal - offset) < 1e-4
    facing = lower.face_normals @ normal > 0.999
    return CutPieces(lower=lower, upper=upper, normal=normal,
                     cut_area_mm2=float(lower.area_faces[on_plane & facing].sum()))
