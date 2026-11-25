"""Group selected faces into connected regions, and project faces onto the bed plane."""
from __future__ import annotations

import numpy as np
import shapely
import trimesh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def connected_regions(mesh: trimesh.Trimesh, mask: np.ndarray) -> list[np.ndarray]:
    """Face index arrays, one per group of selected faces that share edges, ordered by lowest face index."""
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return []
    n = len(mesh.faces)
    adj = mesh.face_adjacency
    keep = mask[adj[:, 0]] & mask[adj[:, 1]] if len(adj) else np.zeros(0, bool)
    edges = adj[keep]
    graph = coo_matrix((np.ones(len(edges)), (edges[:, 0], edges[:, 1])), shape=(n, n))
    _, labels = connected_components(graph, directed=False)
    labels = labels[idx]
    order = np.argsort(labels, kind="stable")
    sorted_labels = labels[order]
    cuts = np.flatnonzero(np.diff(sorted_labels)) + 1
    groups = [idx[part] for part in np.split(order, cuts)]
    groups.sort(key=lambda g: int(g.min()))
    return groups


def region_labels(n_faces: int, regions: list[np.ndarray]) -> np.ndarray:
    """An array giving each face its region number, or -1 when it is in none."""
    labels = np.full(n_faces, -1, dtype=np.int64)
    for i, faces in enumerate(regions):
        labels[faces] = i
    return labels


def weighted_centre(mesh: trimesh.Trimesh, faces: np.ndarray) -> tuple[float, float, float]:
    areas = mesh.area_faces[faces]
    centres = mesh.triangles_center[faces]
    total = float(areas.sum())
    point = centres.mean(axis=0) if total <= 0 else (centres * areas[:, None]).sum(axis=0) / total
    return tuple(round(float(v), 2) for v in point)  # type: ignore[return-value]


def shadow(mesh: trimesh.Trimesh, faces: np.ndarray) -> shapely.Geometry:
    """The outline of `faces` seen from above, as one shapely geometry (empty if they have no area)."""
    if len(faces) == 0:
        return shapely.Polygon()
    tri = mesh.triangles[faces][:, :, :2]
    rings = np.concatenate([tri, tri[:, :1]], axis=1)
    polys = shapely.polygons(rings)
    polys = polys[shapely.area(polys) > 1e-12]
    if len(polys) == 0:
        return shapely.Polygon()
    try:
        merged = shapely.coverage_union_all(polys)
        if merged.is_valid and not merged.is_empty:
            return merged
    except shapely.errors.GEOSException:
        pass
    return shapely.union_all(polys)


def rectangle_sides(geom: shapely.Geometry) -> tuple[float, float]:
    """(shorter, longer) side of the smallest rotated rectangle around `geom`."""
    if geom.is_empty or geom.area <= 0:
        return 0.0, 0.0
    rect = shapely.minimum_rotated_rectangle(geom)
    coords = np.asarray(rect.exterior.coords)[:3]
    a = float(np.linalg.norm(coords[1] - coords[0]))
    b = float(np.linalg.norm(coords[2] - coords[1]))
    return (a, b) if a <= b else (b, a)
