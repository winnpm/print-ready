"""Conservative mesh repair. Nothing with real area is deleted; every action is counted."""
from __future__ import annotations

import numpy as np
import trimesh
from trimesh import grouping
from trimesh import repair as tm_repair

from ..schemas import RepairReport

MAX_HOLE_EDGES = 20  # only small holes are filled; a big opening is usually intentional


def repair(mesh: trimesh.Trimesh) -> tuple[trimesh.Trimesh, RepairReport]:
    """Return a repaired copy of `mesh` and a report of what changed."""
    mesh = mesh.copy()
    report = RepairReport()

    before = len(mesh.vertices)
    mesh.merge_vertices()
    report.merged_vertices = before - len(mesh.vertices)

    keep = mesh.nondegenerate_faces()
    report.removed_degenerate_faces = int((~keep).sum())
    if report.removed_degenerate_faces:
        mesh.update_faces(keep)

    unique = mesh.unique_faces()
    report.removed_duplicate_faces = int((~unique).sum())
    if report.removed_duplicate_faces:
        mesh.update_faces(unique)

    if report.merged_vertices or report.removed_degenerate_faces or report.removed_duplicate_faces:
        mesh.remove_unreferenced_vertices()

    if not mesh.is_winding_consistent:
        tm_repair.fix_winding(mesh)
        report.fixed_winding = True

    if mesh.is_watertight and mesh.volume < 0:
        tm_repair.fix_inversion(mesh)
        report.flipped_normals = True

    if not mesh.is_watertight:
        mesh, report.filled_holes = _fill_small_holes(mesh)

    report.watertight = bool(mesh.is_watertight)
    return mesh, report


def _boundary_loops(mesh: trimesh.Trimesh) -> list[list[int]]:
    """Closed chains of boundary vertices, each in the direction the existing faces run."""
    edges_sorted = mesh.edges_sorted
    once = grouping.group_rows(edges_sorted, require_count=1)
    if len(once) == 0:
        return []
    directed = mesh.edges[once]
    nxt: dict[int, int] = {}
    for a, b in directed:
        if int(a) in nxt:  # a vertex with two outgoing boundary edges is not a simple loop
            return []
        nxt[int(a)] = int(b)
    loops, seen = [], set()
    for start in nxt:
        if start in seen:
            continue
        loop, v = [], start
        while v in nxt and v not in seen:
            seen.add(v)
            loop.append(v)
            v = nxt[v]
        if v == start and len(loop) >= 3:
            loops.append(loop)
    return loops


def _fill_small_holes(mesh: trimesh.Trimesh) -> tuple[trimesh.Trimesh, int]:
    loops = [lp for lp in _boundary_loops(mesh) if len(lp) <= MAX_HOLE_EDGES]
    if not loops:
        return mesh, 0
    vertices = [np.asarray(mesh.vertices)]
    faces = [np.asarray(mesh.faces)]
    next_index = len(mesh.vertices)
    for loop in loops:
        centre = np.asarray(mesh.vertices)[loop].mean(axis=0)
        vertices.append(centre[None, :])
        c = next_index
        next_index += 1
        k = len(loop)
        # The existing faces run a -> b along the boundary, so the patch must run b -> a.
        patch = [(loop[(i + 1) % k], loop[i], c) for i in range(k)]
        faces.append(np.asarray(patch, dtype=faces[0].dtype))
    out = trimesh.Trimesh(vertices=np.vstack(vertices), faces=np.vstack(faces), process=False)
    return out, len(loops)
