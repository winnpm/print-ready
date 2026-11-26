"""Which way up to print: try likely orientations, score them cheaply, re-check the best ones."""
from __future__ import annotations

import numpy as np
import trimesh
from scipy.spatial import ConvexHull

from ..geometry.simplify import simplified
from ..risks import PrintSetup, analyze
from ..risks.basic import check_build_volume
from ..risks.overhang import check_bridges, check_overhangs
from ..risks.stability import check_bed_adhesion, check_tipping, check_warping
from ..schemas import OrientationCandidate, Severity

ORIENTATION_CHECKS = [check_build_volume, check_bed_adhesion, check_tipping, check_overhangs, check_bridges,
                      check_warping]
HULL_DIRECTIONS = 20
HULL_POINTS = 20_000
SEARCH_FACES = 100_000   # the search compares orientations, so a lighter copy of a big mesh is enough
SAME_DIRECTION_DEG = 3.0
MAX_HULL_FACES = 2000
SUPPORT_WEIGHT, HEIGHT_WEIGHT, CONTACT_WEIGHT, CONTACT_CAP_MM2 = 1.0, 2.0, 0.5, 400.0
NO_FIT_PENALTY = 1e9
QUARTER_TURN = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
AXES = np.array([[0, 0, -1], [0, 0, 1], [1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0]], dtype=float)


def rotation_to_down(d: np.ndarray) -> np.ndarray:
    """The rotation that turns direction `d` (in the model) to point straight down (-Z)."""
    d = np.asarray(d, dtype=float)
    d = d / np.linalg.norm(d)
    target = np.array([0.0, 0.0, -1.0])
    c = float(d @ target)
    axis = np.cross(d, target)
    s = float(np.linalg.norm(axis))
    if s < 1e-12:
        if c > 0:
            return np.eye(3)
        # Pointing straight up: a half turn about any axis at right angles to it.
        perp = np.cross(d, [1.0, 0.0, 0.0])
        if np.linalg.norm(perp) < 1e-6:
            perp = np.cross(d, [0.0, 1.0, 0.0])
        perp /= np.linalg.norm(perp)
        return 2.0 * np.outer(perp, perp) - np.eye(3)
    # Axis-angle form with atan2 stays accurate right up to a half turn (the (1 - c) / s² form does not).
    axis /= s
    theta = np.arctan2(s, c)
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + np.sin(theta) * k + (1 - np.cos(theta)) * (k @ k)


def _directions(mesh: trimesh.Trimesh) -> np.ndarray:
    """The 6 axes and the hull's largest flat sides, with near-duplicates merged (largest first)."""
    found: list[np.ndarray] = list(AXES)
    try:
        points = np.asarray(mesh.vertices)
        if len(points) > HULL_POINTS:  # the hull only proposes directions, so a sample of the vertices is enough
            points = points[np.random.default_rng(0).choice(len(points), HULL_POINTS, replace=False)]
        hull = ConvexHull(points)
        normals = hull.equations[:, :3]
        tri = points[hull.simplices]
        areas = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
        order = np.argsort(-areas)[:MAX_HULL_FACES]
        groups: list[list] = []  # [direction, area]
        cos_tol = np.cos(np.radians(SAME_DIRECTION_DEG))
        for i in order:
            for g in groups:
                if g[0] @ normals[i] > cos_tol:
                    g[1] += areas[i]
                    break
            else:
                groups.append([normals[i], float(areas[i])])
        groups.sort(key=lambda g: -g[1])
        found += [g[0] for g in groups[:HULL_DIRECTIONS]]
    except Exception:  # a degenerate hull (flat part): the axes still give candidates
        pass
    unique: list[np.ndarray] = []
    cos_tol = np.cos(np.radians(SAME_DIRECTION_DEG))
    for d in found:
        d = d / np.linalg.norm(d)
        if all(d @ u <= cos_tol for u in unique):
            unique.append(d)
    return np.asarray(unique)


def find_orientations(mesh: trimesh.Trimesh, setup: PrintSetup, current: object = None,
                      limit: int = 5) -> list[OrientationCandidate]:
    work, _ = simplified(mesh, SEARCH_FACES)
    normals = np.asarray(work.face_normals)
    areas = np.asarray(work.area_faces)
    centroids = np.asarray(work.triangles_center)
    vertices = np.asarray(work.vertices)
    faces = np.asarray(work.faces)
    bed = np.asarray(setup.bed_mm, dtype=float)
    layer = setup.layer_mm

    scored = []
    for d in _directions(work):
        r = rotation_to_down(d)
        nz = normals @ r[2]
        zv = vertices @ r[2]
        z0 = float(zv.min())
        height = float(zv.max()) - z0
        lean = np.degrees(np.arcsin(np.clip(-nz, -1.0, 1.0)))
        above = (centroids @ r[2]) - z0 > layer
        support = float(areas[(lean > setup.overhang_limit_deg) & above].sum())
        touching = (nz < -0.5) & (zv[faces].max(axis=1) - z0 <= layer / 2)
        contact = float((areas[touching] * -nz[touching]).sum())
        dx = float(np.ptp(vertices @ r[0]))
        dy = float(np.ptp(vertices @ r[1]))
        fits = height <= bed[2] + 1e-6 and dx <= bed[0] + 1e-6 and dy <= bed[1] + 1e-6
        if not fits and height <= bed[2] + 1e-6 and dy <= bed[0] + 1e-6 and dx <= bed[1] + 1e-6:
            r, fits = QUARTER_TURN @ r, True
        score = (SUPPORT_WEIGHT * support + HEIGHT_WEIGHT * height
                 - CONTACT_WEIGHT * min(contact, CONTACT_CAP_MM2) + (0 if fits else NO_FIT_PENALTY))
        scored.append((score, d, r, support, contact, height, bool(fits)))
    scored.sort(key=lambda x: x[0])

    current_down = None
    if current is not None:
        current_down = np.asarray(current, dtype=float).T @ np.array([0.0, 0.0, -1.0])

    out = []
    for score, d, r, support, contact, height, fits in scored[:limit]:
        report = analyze(work, r, setup, checks=ORIENTATION_CHECKS)
        critical = sum(1 for x in report.risks if x.severity == Severity.critical)
        warnings = sum(1 for x in report.risks if x.severity == Severity.warning)
        out.append(OrientationCandidate(
            rotation=tuple(tuple(float(v) for v in row) for row in r),  # type: ignore[arg-type]
            down=tuple(float(v) for v in d),  # type: ignore[arg-type]
            support_area_mm2=round(support, 1), contact_mm2=round(contact, 1), height_mm=round(height, 2),
            fits=fits, score=round(float(min(score, NO_FIT_PENALTY)), 2), critical=critical, warnings=warnings,
            reason=_reason(support, contact, height, fits),
            current=bool(current_down is not None and float(current_down @ d) > np.cos(np.radians(SAME_DIRECTION_DEG))),
        ))
    return out


def _reason(support: float, contact: float, height: float, fits: bool) -> str:
    if not fits:
        return "Does not fit on the printer this way up."
    need = "Needs no support" if support < 1 else f"About {support:.0f} mm² needs support"
    return f"{need}, {height:.0f} mm tall, and {contact:.0f} mm² sits on the bed."
