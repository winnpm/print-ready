"""Writes the fixtures the frontend unit tests compare against. Skipped unless FIXTURE_DIR is set.

    docker compose run --rm -T -v "$PWD/frontend/test/fixtures:/fixtures" -e FIXTURE_DIR=/fixtures \
        backend pytest -q tests/test_frontend_fixtures.py
"""
import json
import os
from pathlib import Path

import numpy as np
import pytest

from app.geometry.transform import placed
from app.planning.slicer import slice_part
from app.profiles import material, printer
from app.schemas import PrintSettings

from .conftest import SAMPLES

FIXTURE_DIR = os.environ.get("FIXTURE_DIR")
pytestmark = pytest.mark.skipif(not FIXTURE_DIR, reason="FIXTURE_DIR is not set")

SAMPLE_NAMES = ("02_overhang_wedge.stl", "04_tall_pin.stl", "10_ball.stl")


def _rot_x(deg: float) -> np.ndarray:
    a = np.radians(deg)
    return np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])


def _rot_z(deg: float) -> np.ndarray:
    a = np.radians(deg)
    return np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])


def test_write_placement_fixture():
    out = Path(FIXTURE_DIR)
    out.mkdir(parents=True, exist_ok=True)
    rotations = {"identity": np.eye(3), "tilted": _rot_z(30) @ _rot_x(70)}
    cases = []
    for name in SAMPLE_NAMES:
        mesh = SAMPLES[name][0]()
        for label, r in rotations.items():
            cases.append({
                "name": f"{name}:{label}",
                "positions": np.asarray(mesh.vertices, float).ravel().tolist(),
                "indices": np.asarray(mesh.faces, int).ravel().tolist(),
                "rotation": r.tolist(),
                "placed": np.asarray(placed(mesh, r).vertices, float).ravel().tolist(),
            })
    (out / "placement.json").write_text(json.dumps({"cases": cases}))
    assert len(cases) == 6


def test_write_cube_toolpath_fixture(tmp_path):
    out = Path(FIXTURE_DIR)
    out.mkdir(parents=True, exist_ok=True)
    _, toolpath = slice_part(SAMPLES["01_calibration_cube.stl"][0](), printer("bambu_x1c"), material("pla"),
                             PrintSettings(printer_id="bambu_x1c"), tmp_path)
    if toolpath is None:
        pytest.skip("PrusaSlicer is not installed, so there is no toolpath to write")
    (out / "cube.toolpath.bin").write_bytes(toolpath.to_bytes())
    (out / "cube.toolpath.json").write_text(json.dumps(toolpath.header()))
