"""Surfaces that hang out over empty space: sloped overhangs and flat undersides (bridges)."""
from __future__ import annotations

import numpy as np
import shapely

from ..schemas import Risk, RiskType, Severity
from .context import CheckContext, new_risk
from .regions import connected_regions, region_labels, weighted_centre
from .thickness import blocked_below

FLAT_DEG = 80.0               # leaning out more than this is a flat underside, handled as a bridge
MIN_REGION_MM2 = 4.0          # smaller areas are ignored
CRITICAL_OVERHANG_MM2 = 400.0
MAX_DISTANCE_POINTS = 5000    # points sampled per region when measuring how far it is from support


BLOCKED_SHARE = 0.5           # more than this much of a region with the model below it: bed supports can't reach


def _support_reach(ctx: CheckContext, faces: np.ndarray) -> str:
    """'none' (supports off), 'held' (supports will be printed under it) or 'blocked' (bed-only supports can't)."""
    mode = ctx.setup.supports
    if mode == "off":
        return "none"
    if mode == "bed_only" and blocked_below(ctx, faces) > BLOCKED_SHARE:
        return "blocked"
    return "held"


def _held_risk(type_: RiskType, ctx: CheckContext, faces: np.ndarray, what: str, **metrics) -> Risk:
    return new_risk(
        type_, Severity.info, f"{what} held up by supports",
        f"Supports will be printed under this {what.lower()} and snapped off afterwards. The surface there comes out "
        "rougher than the rest.",
        "Nothing to do. If this surface must look good, try another way up instead of supports.",
        faces=faces, location=weighted_centre(ctx.mesh, faces), held_by_supports=True, **metrics,
    )


def _blocked_risk(type_: RiskType, ctx: CheckContext, faces: np.ndarray, what: str, **metrics) -> Risk:
    return new_risk(
        type_, Severity.warning, f"Bed supports can't reach this {what.lower()}",
        f"Supports are set to start from the bed only, but another part of the model is below this {what.lower()}, "
        "so nothing will hold it up.",
        "Set supports to everywhere, or turn the part so this surface faces up or lies on the bed.",
        faces=faces, location=weighted_centre(ctx.mesh, faces), held_by_supports=True, **metrics,
    )


def check_overhangs(ctx: CheckContext) -> list[Risk]:
    limit = ctx.setup.overhang_limit_deg
    lean = ctx.overhang_deg
    mask = (lean > limit) & (lean <= FLAT_DEG) & ctx.above_bed
    risks = []
    for faces in connected_regions(ctx.mesh, mask):
        area = float(ctx.areas[faces].sum())
        if area < MIN_REGION_MM2:
            continue
        worst = float(lean[faces].max())
        numbers = {"area_mm2": area, "max_angle_deg": worst, "limit_deg": limit}
        reach = _support_reach(ctx, faces)
        if reach == "held":
            risks.append(_held_risk(RiskType.overhang, ctx, faces, "Overhang", **numbers))
            continue
        if reach == "blocked":
            risks.append(_blocked_risk(RiskType.overhang, ctx, faces, "Overhang", **numbers))
            continue
        severity = Severity.critical if area > CRITICAL_OVERHANG_MM2 else Severity.warning
        risks.append(new_risk(
            RiskType.overhang, severity, "Overhang needs support",
            f"About {area:.0f} mm² of surface leans out up to {worst:.0f}° from vertical. Past "
            f"{limit:.0f}° each layer has too little underneath it, so it droops or curls.",
            "Turn on supports for this area, or rotate the part so this surface faces up or lies on the bed.",
            faces=faces, location=weighted_centre(ctx.mesh, faces), **numbers,
        ))
    return risks


def check_bridges(ctx: CheckContext) -> list[Risk]:
    mask = (ctx.overhang_deg > FLAT_DEG) & ctx.above_bed
    regions = [r for r in connected_regions(ctx.mesh, mask) if float(ctx.areas[r].sum()) >= MIN_REGION_MM2]
    if not regions:
        return []
    anchors = _anchor_lines(ctx, regions)
    limit = ctx.setup.bridge_limit_mm
    rng = np.random.default_rng(0)
    risks = []
    for i, faces in enumerate(regions):
        area = float(ctx.areas[faces].sum())
        where = weighted_centre(ctx.mesh, faces)
        height = float(ctx.centroids[faces, 2].mean())
        span = None
        if anchors[i] is not None:
            points = _region_points(ctx, faces, rng)
            span = 2.0 * float(shapely.distance(shapely.points(points), anchors[i]).max())
        needs_help = anchors[i] is None or span > limit
        reach = _support_reach(ctx, faces) if needs_help else "none"
        if reach in ("held", "blocked"):
            maker = _held_risk if reach == "held" else _blocked_risk
            what = "Bridge" if anchors[i] is not None else "Flat underside"
            extra = {"span_mm": span, "limit_mm": limit} if span is not None else {}
            risks.append(maker(RiskType.bridge, ctx, faces, what, area_mm2=area, height_mm=height, **extra))
            continue
        if anchors[i] is None:
            risks.append(new_risk(
                RiskType.bridge, Severity.warning, "Flat underside with nothing below",
                f"A flat area of about {area:.0f} mm², {height:.1f} mm up, is not held up by any wall. "
                "The first layer of it would be laid in mid-air.",
                "Turn on supports for this area, or rotate the part so this face sits on the bed.",
                faces=faces, location=where, area_mm2=area, height_mm=height,
            ))
            continue
        farthest = span / 2.0
        ok = span <= limit
        risks.append(new_risk(
            RiskType.bridge, Severity.info if ok else Severity.warning,
            "Short bridge" if ok else "Long bridge will sag",
            f"A flat underside of about {area:.0f} mm² is held up only at its edges. Its farthest point is "
            f"{farthest:.1f} mm from support, so it spans about {span:.0f} mm "
            f"({'within' if ok else 'beyond'} the {limit:.0f} mm this material can bridge).",
            "This should print fine with the part cooling fan on." if ok else
            "Turn on supports under it, add a pillar in the middle, or rotate the part.",
            faces=faces, location=where, area_mm2=area, span_mm=span, limit_mm=limit,
        ))
    return risks


def _anchor_lines(ctx: CheckContext, regions: list[np.ndarray]) -> list[shapely.Geometry | None]:
    """For each region, the edges (seen from above) where a wall below it holds it up."""
    mesh = ctx.mesh
    labels = region_labels(len(mesh.faces), regions)
    adj = mesh.face_adjacency
    edges = mesh.face_adjacency_edges
    la, lb = labels[adj[:, 0]], labels[adj[:, 1]]
    boundary = (la != lb) & ((la >= 0) | (lb >= 0))
    adj, edges, la, lb = adj[boundary], edges[boundary], la[boundary], lb[boundary]
    # Each boundary pair can border one region on each side; handle both sides.
    out: list[list[np.ndarray]] = [[] for _ in regions]
    vertices = np.asarray(mesh.vertices)
    for inside_label, outside_face in ((la, adj[:, 1]), (lb, adj[:, 0])):
        sel = inside_label >= 0
        if not sel.any():
            continue
        e = edges[sel]
        mid_z = vertices[e][:, :, 2].mean(axis=1)
        below = ctx.centroids[outside_face[sel], 2] < mid_z - 1e-6
        for label, seg in zip(inside_label[sel][below], vertices[e[below]][:, :, :2]):
            out[int(label)].append(seg)
    return [shapely.multilinestrings(np.asarray(segs)) if segs else None for segs in out]


def _region_points(ctx: CheckContext, faces: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Points spread evenly over the region seen from above, so the farthest point is not missed."""
    tri = ctx.mesh.triangles[faces][:, :, :2]
    area = float(ctx.areas[faces].sum())
    step = max(0.25, np.sqrt(area / MAX_DISTANCE_POINTS))
    edges = np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2).max(axis=1)
    splits = np.clip(np.ceil(edges / step), 1, 40).astype(int)
    chunks = []
    for k in np.unique(splits):
        i, j = np.meshgrid(np.arange(k + 1), np.arange(k + 1), indexing="ij")
        keep = (i + j) <= k
        a, b = i[keep] / k, j[keep] / k
        weights = np.stack([1 - a - b, a, b], axis=1)            # barycentric grid
        chunks.append(np.einsum("pw,twc->tpc", weights, tri[splits == k]).reshape(-1, 2))
    pts = np.vstack(chunks)
    if len(pts) > 4 * MAX_DISTANCE_POINTS:
        pts = pts[rng.choice(len(pts), 4 * MAX_DISTANCE_POINTS, replace=False)]
    return pts
