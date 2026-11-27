"""Wall thickness, measured by casting rays from the surface into the part."""
from __future__ import annotations

import numpy as np

from ..schemas import Risk, RiskType, Severity
from .context import CheckContext, new_risk
from .regions import connected_regions, weighted_centre

MAX_RAYS = 20_000
START_OFFSET_MM = 1e-4
REACH_FACTOR = 1.5   # rays look only this far past "two lines thick": anything thicker is fine
MIN_REGION_MM2 = 1.0
MAX_REGIONS = 10     # beyond this, one tier's regions are reported together


def blocked_below(ctx: CheckContext, faces: np.ndarray, max_rays: int = 200) -> float:
    """Share of `faces` (sampled) that have another part of the model straight below them, so supports from the
    bed cannot reach them."""
    if len(faces) == 0:
        return 0.0
    pick = np.asarray(faces)
    if len(pick) > max_rays:
        weights = ctx.areas[pick] / ctx.areas[pick].sum()
        pick = np.sort(np.random.default_rng(0).choice(pick, max_rays, replace=False, p=weights))
    origins = ctx.centroids[pick] - np.array([0.0, 0.0, 1e-3])
    ends = origins.copy()
    ends[:, 2] = -1.0
    down = np.tile([0.0, 0.0, -1.0], (len(pick), 1))
    rays, tris = _candidates(ctx.mesh, origins, ends)
    keep = tris != pick[rays]
    rays, tris = rays[keep], tris[keep]
    if rays.size == 0:
        return 0.0
    t = _hit_distance(ctx.mesh.triangles[tris], origins[rays], down[rays])
    hit = (t > 1e-6) & (t < origins[rays, 2] - ctx.setup.layer_mm)
    blocked = np.zeros(len(pick), dtype=bool)
    blocked[rays[hit]] = True
    return float(blocked.mean())


def wall_thickness(ctx: CheckContext) -> np.ndarray:
    """Thickness at each face in mm (inf where it was not measured or the ray left the part)."""
    mesh = ctx.mesh
    n = len(mesh.faces)
    thickness = np.full(n, np.inf)
    usable = np.flatnonzero((ctx.areas > 0) & (np.linalg.norm(ctx.normals, axis=1) > 0.5))
    if usable.size == 0:
        return thickness
    if usable.size > MAX_RAYS:
        weights = ctx.areas[usable] / ctx.areas[usable].sum()
        sample = np.sort(np.random.default_rng(0).choice(usable, MAX_RAYS, replace=False, p=weights))
    else:
        sample = usable
    directions = -ctx.normals[sample]
    origins = ctx.centroids[sample] + directions * START_OFFSET_MM
    reach = REACH_FACTOR * 2 * ctx.setup.line_width_mm
    ray_index, tri_index = _candidates(mesh, origins, origins + directions * reach)
    keep = tri_index != sample[ray_index]
    # A real wall is left through a surface facing the same way as the ray.
    keep &= (ctx.normals[tri_index] * directions[ray_index]).sum(axis=1) > 0
    ray_index, tri_index = ray_index[keep], tri_index[keep]
    if ray_index.size == 0:
        return thickness
    t = _hit_distance(mesh.triangles[tri_index], origins[ray_index], directions[ray_index])
    ok = (t > 0) & (t <= reach)
    if not ok.any():
        return thickness
    nearest = np.full(len(sample), np.inf)
    np.minimum.at(nearest, ray_index[ok], t[ok] + START_OFFSET_MM)
    thickness[sample] = nearest
    return thickness


def _candidates(mesh, starts: np.ndarray, ends: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(ray, triangle) pairs whose bounding boxes overlap, from the mesh's spatial index."""
    lo, hi = np.minimum(starts, ends), np.maximum(starts, ends)
    tree = mesh.triangles_tree
    # rtree's bulk `intersection_v` returns None once a query has more than a few hits (rtree 1.4.0), so
    # query one box at a time. 20,000 short boxes take well under a second.
    rays, tris = [], []
    for i, box in enumerate(np.hstack([lo, hi])):
        hits = list(tree.intersection(box))
        rays.extend([i] * len(hits))
        tris.extend(hits)
    return np.asarray(rays, dtype=np.int64), np.asarray(tris, dtype=np.int64)


def _hit_distance(tri: np.ndarray, origin: np.ndarray, direction: np.ndarray) -> np.ndarray:
    """Distance along each ray to its paired triangle (Moller-Trumbore), or -1 when it misses."""
    e1 = tri[:, 1] - tri[:, 0]
    e2 = tri[:, 2] - tri[:, 0]
    p = np.cross(direction, e2)
    det = (e1 * p).sum(axis=1)
    hit = np.abs(det) > 1e-12
    inv = np.where(hit, 1.0 / np.where(hit, det, 1.0), 0.0)
    s = origin - tri[:, 0]
    u = (s * p).sum(axis=1) * inv
    q = np.cross(s, e1)
    v = (direction * q).sum(axis=1) * inv
    t = (e2 * q).sum(axis=1) * inv
    eps = 1e-9
    hit &= (u >= -eps) & (v >= -eps) & (u + v <= 1 + eps)
    return np.where(hit, t, -1.0)


def check_thin_walls(ctx: CheckContext) -> list[Risk]:
    t = wall_thickness(ctx)
    nozzle = ctx.setup.nozzle_mm
    two_lines = 2 * ctx.setup.line_width_mm
    sampled = len(ctx.mesh.faces) > MAX_RAYS
    tiers = (
        (Severity.critical, t < nozzle, "Too thin to print",
         f"thinner than the {nozzle:.1f} mm nozzle, so the slicer will leave it out",
         "Make it at least {lim:.1f} mm thick in your CAD tool, or use a smaller nozzle."),
        (Severity.warning, (t >= nozzle) & (t < two_lines), "Thin wall",
         f"thinner than two lines of plastic ({two_lines:.1f} mm), so it prints as a single weak line",
         "Make it at least {lim:.1f} mm thick if it carries load. Thin is fine for decoration."),
    )
    risks = []
    for severity, mask, title, why, fix in tiers:
        regions = connected_regions(ctx.mesh, mask)
        if not sampled:
            regions = [r for r in regions if float(ctx.areas[r].sum()) >= MIN_REGION_MM2]
        if not regions:
            continue
        many = len(regions) > MAX_REGIONS
        if many:
            regions = [np.concatenate(regions)]
        for faces in regions:
            thinnest = float(t[faces].min())
            where = "Walls in many places are" if many else "Part of the wall is"
            risks.append(new_risk(
                RiskType.thin_wall, severity, title,
                f"{where} only {thinnest:.2f} mm thick. That is {why}.",
                fix.format(lim=two_lines), faces=faces, location=weighted_centre(ctx.mesh, faces),
                thinnest_mm=thinnest, nozzle_mm=nozzle, sampled=sampled,
            ))
    return risks
