"""Build the sample models, one per kind of print risk.

    python make_samples.py            # writes the .stl files next to this script

Each entry in SAMPLES maps a file name to (builder, expected risk type, expected severity). The tests import
this module, so the expectations live in one place.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh


def _box(size, at=(0.0, 0.0, 0.0)) -> trimesh.Trimesh:
    """A box with its lowest corner at `at`."""
    box = trimesh.creation.box(extents=size)
    box.apply_translation(np.asarray(at, dtype=float) + np.asarray(size, dtype=float) / 2)
    return box


def _union(*parts: trimesh.Trimesh) -> trimesh.Trimesh:
    return trimesh.boolean.union(list(parts), engine="manifold")


def calibration_cube() -> trimesh.Trimesh:
    return _box((20, 20, 20))


def overhang_wedge() -> trimesh.Trimesh:
    """A block that widens upward: both sloped sides lean out 56° from vertical."""
    bottom = [(x, y, 0) for x in (0, 10) for y in (0, 10)]
    middle = [(x, y, 10) for x in (-15, 25) for y in (0, 10)]
    top = [(x, y, 15) for x in (-15, 25) for y in (0, 10)]
    return trimesh.convex.convex_hull(np.asarray(bottom + middle + top, dtype=float))


def thin_wall_box() -> trimesh.Trimesh:
    """An open box with 0.6 mm walls: printable with a 0.4 mm nozzle, but weak."""
    outer = _box((40, 40, 25))
    inner = _box((38.8, 38.8, 30), at=(0.6, 0.6, 2))
    return trimesh.boolean.difference([outer, inner], engine="manifold")


def tall_pin() -> trimesh.Trimesh:
    return _box((6, 6, 60))


def large_flat_plate() -> trimesh.Trimesh:
    return _box((200, 150, 3))


def sealed_cavity() -> trimesh.Trimesh:
    """A 30 mm cube with a closed 15 mm hollow in the middle."""
    outer = _box((30, 30, 30))
    hollow = _box((15, 15, 15), at=(7.5, 7.5, 7.5))
    hollow.invert()
    return trimesh.util.concatenate([outer, hollow])


def short_bridge() -> trimesh.Trimesh:
    """Two pillars 8 mm apart joined by a deck: a bridge a printer can manage."""
    return _union(_box((10, 10, 15)), _box((10, 10, 15), at=(18, 0, 0)), _box((28, 10, 3), at=(0, 0, 15)))


def designed_in_inches() -> trimesh.Trimesh:
    """A 2 x 1 x 0.75 block: sensible in inches, tiny in millimetres."""
    return _box((2, 1, 0.75))


def too_big() -> trimesh.Trimesh:
    return _box((300, 40, 10))


def ball() -> trimesh.Trimesh:
    return trimesh.creation.icosphere(subdivisions=3, radius=15)


def floating_piece() -> trimesh.Trimesh:
    """A cube with a second cube hanging 10 mm above it, not connected."""
    return trimesh.util.concatenate([_box((10, 10, 10)), _box((10, 10, 10), at=(0, 0, 20))])


SAMPLES = {
    "01_calibration_cube.stl": (calibration_cube, None, None),
    "02_overhang_wedge.stl": (overhang_wedge, "overhang", "warning"),
    "03_thin_wall_box.stl": (thin_wall_box, "thin_wall", "warning"),
    "04_tall_pin.stl": (tall_pin, "tipping", "warning"),
    "05_large_flat_plate.stl": (large_flat_plate, "warping", "warning"),
    "06_sealed_cavity.stl": (sealed_cavity, "sealed_cavity", "warning"),
    "07_short_bridge.stl": (short_bridge, "bridge", "info"),
    "08_designed_in_inches.stl": (designed_in_inches, "units", "warning"),
    "09_too_big.stl": (too_big, "build_volume", "critical"),
    "10_ball.stl": (ball, "bed_adhesion", "critical"),
    "11_floating_piece.stl": (floating_piece, "separate_pieces", "warning"),
}


def main() -> None:
    here = Path(__file__).resolve().parent
    for name, (build, _, _) in SAMPLES.items():
        build().export(here / name)
        print("wrote", name)


if __name__ == "__main__":
    main()
