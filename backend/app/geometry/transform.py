"""Pure functions that turn a stored mesh into a placed or scaled copy."""
from __future__ import annotations

import numpy as np
import trimesh

from .errors import BadRotation, BadScale

ROTATION_TOLERANCE = 1e-6


def check_rotation(rotation: object) -> np.ndarray:
    """Return `rotation` as a 3x3 float array, or raise BadRotation if it is not a proper rotation."""
    try:
        r = np.asarray(rotation, dtype=float)
    except (TypeError, ValueError) as exc:
        raise BadRotation("The rotation must be a 3x3 matrix of numbers.") from exc
    if r.shape != (3, 3) or not np.isfinite(r).all():
        raise BadRotation("The rotation must be a 3x3 matrix of numbers.")
    if not np.allclose(r @ r.T, np.eye(3), atol=ROTATION_TOLERANCE):
        raise BadRotation("The rotation would stretch or skew the part. Use a pure rotation.")
    if abs(np.linalg.det(r) - 1.0) > ROTATION_TOLERANCE:
        raise BadRotation("The rotation would mirror the part. Use a pure rotation.")
    return r


def placed(mesh: trimesh.Trimesh, rotation: object = None) -> trimesh.Trimesh:
    """A copy of `mesh` rotated, dropped so its lowest point is z = 0, and centred on x and y."""
    r = np.eye(3) if rotation is None else check_rotation(rotation)
    out = mesh.copy()
    centre = out.centroid
    out.vertices = (np.asarray(out.vertices) - centre) @ r.T
    low, high = out.bounds
    shift = np.array([-(low[0] + high[0]) / 2.0, -(low[1] + high[1]) / 2.0, -low[2]])
    out.vertices = np.asarray(out.vertices) + shift
    return out


def scaled(mesh: trimesh.Trimesh, factor: float) -> trimesh.Trimesh:
    """A copy of `mesh` scaled uniformly about the origin."""
    if not np.isfinite(factor) or factor <= 0:
        raise BadScale("The scale factor must be a number greater than zero.")
    out = mesh.copy()
    out.vertices = np.asarray(out.vertices) * float(factor)
    return out
