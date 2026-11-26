"""Spec 03, Requirements 6-7: slicing, estimates and the print preview toolpath."""
import time

import numpy as np
import pytest
import trimesh

import app.planning.slicer as slicer
from app.planning.slicer import slice_part
from app.planning.toolpath import KINDS, Toolpath, parse_duration, read_toolpath
from app.profiles import material, printer
from app.schemas import ESTIMATE_NOTE, PrintSettings

from .conftest import SAMPLES

X1C, PLA = printer("bambu_x1c"), material("pla")


def settings(**kw):
    return PrintSettings(printer_id="bambu_x1c", **kw)


@pytest.fixture(scope="module")
def cube_slice(tmp_path_factory):
    out = tmp_path_factory.mktemp("cube")
    est, path = slice_part(SAMPLES["01_calibration_cube.stl"][0](), X1C, PLA, settings(), out, settings_hash="h1")
    return est, path, out


# ------------------------------------------------------- Requirement 6 ---

def test_cube_slices_with_plausible_numbers(cube_slice):
    est, _, out = cube_slice
    assert est.source == "slicer" and est.rough_reason is None
    # 20 mm cube, 2 walls, 4 top / 3 bottom layers, 15% infill: about 2,900 mm³ of PLA, so about 3.6 g.
    assert 2.5 <= est.filament_g <= 6
    assert 10 * 60 <= est.time_s <= 60 * 60
    assert est.part_g + est.support_g + est.adhesion_g == pytest.approx(est.filament_g, abs=0.02)
    assert est.cost == pytest.approx(est.filament_g / 1000 * PLA.price_per_kg, abs=0.01)
    assert est.settings_hash == "h1" and est.gcode_available and (out / "part.gcode").exists()


def test_slicer_estimate_carries_the_note(cube_slice):
    assert cube_slice[0].note == ESTIMATE_NOTE
    assert "firmware" in ESTIMATE_NOTE and "slicer you print with" in ESTIMATE_NOTE


def test_supports_add_support_weight(tmp_path):
    wedge = SAMPLES["02_overhang_wedge.stl"][0]()
    without, _ = slice_part(wedge, X1C, PLA, settings(supports="off"), tmp_path / "a")
    with_, _ = slice_part(wedge, X1C, PLA, settings(supports="bed_only"), tmp_path / "b")
    assert without.support_g == 0
    assert with_.support_g > 0.1 and with_.filament_g > without.filament_g


def test_brim_and_raft_count_as_adhesion(tmp_path, cube_slice):
    cube = SAMPLES["01_calibration_cube.stl"][0]()
    brim, _ = slice_part(cube, X1C, PLA, settings(adhesion="brim"), tmp_path / "brim")
    raft, path = slice_part(cube, X1C, PLA, settings(adhesion="raft"), tmp_path / "raft")
    skirt = cube_slice[0]
    assert brim.adhesion_g > skirt.adhesion_g
    assert raft.adhesion_g > brim.adhesion_g and raft.support_g == 0
    assert len(path.layer_z) == len(cube_slice[1].layer_z) + 3


def test_slower_printer_takes_longer(tmp_path, cube_slice):
    generic, _ = slice_part(SAMPLES["01_calibration_cube.stl"][0](), printer("generic_220"), PLA,
                            PrintSettings(), tmp_path)
    assert generic.time_s > cube_slice[0].time_s


def test_missing_slicer_gives_labelled_rough_estimate(tmp_path, monkeypatch):
    monkeypatch.setattr(slicer, "SLICER", "/nonexistent/prusa-slicer")
    est, path = slice_part(SAMPLES["01_calibration_cube.stl"][0](), X1C, PLA, settings(), tmp_path)
    assert est.source == "rough" and path is None
    assert "not installed" in est.rough_reason and "rough" in est.rough_reason
    assert est.filament_g > 0 and est.time_s > 0 and not est.gcode_available
    assert est.note != ESTIMATE_NOTE


def test_timeout_gives_rough_estimate(tmp_path):
    est, _ = slice_part(SAMPLES["03_thin_wall_box.stl"][0](), X1C, PLA, settings(), tmp_path, timeout_s=0.001)
    assert est.source == "rough" and "longer than" in est.rough_reason
    assert not (tmp_path / "part.gcode").exists()


def test_slicer_error_is_reported(tmp_path):
    too_big = SAMPLES["09_too_big.stl"][0]()
    est, _ = slice_part(too_big, X1C, PLA, settings(), tmp_path)
    assert est.source == "rough" and "could not slice" in est.rough_reason


def test_big_mesh_is_simplified_for_the_slicer(tmp_path):
    ball = trimesh.creation.icosphere(subdivisions=7, radius=20)   # 327,680 triangles
    est, _ = slice_part(ball, X1C, PLA, settings(adhesion="raft", supports="bed_only"), tmp_path)
    assert est.simplified and est.source == "slicer"


# ------------------------------------------------------- Requirement 7 ---

def test_cube_toolpath_layers(cube_slice):
    _, path, _ = cube_slice
    assert path.layer_z[-1] == pytest.approx(20.0, abs=1e-4)
    gaps = np.diff(path.layer_z)
    assert np.allclose(gaps, 0.2, atol=1e-4)            # every layer after the first is 0.2 mm
    assert path.layer_start[0] == 0 and np.all(np.diff(path.layer_start.astype(int)) >= 0)
    assert path.settings_hash == "h1"


def test_toolpath_grams_match_the_slicer_total(cube_slice):
    est, path, _ = cube_slice
    assert path.total_grams == pytest.approx(est.filament_g, rel=0.02)


def test_toolpath_kinds_and_times(cube_slice):
    _, path, _ = cube_slice
    assert {"outer_wall", "inner_wall", "infill", "top_surface"} <= set(path.grams)
    assert set(path.grams) <= set(KINDS)
    assert len(path.layer_time_s) == len(path.layer_z) and all(len(r) == len(KINDS) for r in path.layer_time_s)
    assert sum(path.time_s.values()) == pytest.approx(sum(map(sum, path.layer_time_s)), rel=1e-6)


def test_binary_form_round_trips(cube_slice):
    _, path, _ = cube_slice
    data = path.to_bytes()
    back = Toolpath.from_bytes(data)
    assert np.array_equal(back.segments, path.segments) and np.array_equal(back.kind, path.kind)
    assert np.array_equal(back.layer_start, path.layer_start)
    assert np.allclose(back.layer_z, path.layer_z)
    assert back.header()["times_are_approximate"] is True
    assert len(data) < len(path.kind) * 18 + 50_000  # about 17 bytes a move, plus the header


def test_thinning_keeps_every_non_infill_move(cube_slice):
    _, path, out = cube_slice
    full = read_toolpath(out / "part.gcode", PLA.density_g_cm3)
    limit = len(full.kind) // 2
    thin = read_toolpath(out / "part.gcode", PLA.density_g_cm3, max_segments=limit)
    infill = {KINDS.index("infill"), KINDS.index("solid_infill")}
    def others(p):
        return int(np.sum(~np.isin(p.kind, list(infill))))
    assert thin.thinned and not full.thinned
    assert len(thin.kind) <= limit
    assert others(thin) == others(full)
    assert len(thin.layer_start) == len(full.layer_start)
    assert thin.total_grams == pytest.approx(full.total_grams)  # weights are counted before thinning


def test_reading_the_cube_is_fast(cube_slice):
    _, _, out = cube_slice
    start = time.monotonic()
    read_toolpath(out / "part.gcode", PLA.density_g_cm3)
    assert time.monotonic() - start < 1.0


@pytest.mark.parametrize("text, seconds", [("1h 2m 3s", 3723), ("45s", 45), ("2d 0h 1m 0s", 172860), ("", 0)])
def test_parse_duration(text, seconds):
    assert parse_duration(text) == seconds
