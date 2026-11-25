"""Example tests for spec 01 (geometry). Property tests are in test_geometry_properties.py."""
import io
import zipfile

import numpy as np
import pytest
import trimesh

from app.geometry import (
    BadRotation, BadScale, CorruptFile, EmptyModel, TooLarge, UnsupportedFormat,
    check_rotation, guess_units, load_model, measure, placed, repair, scaled,
)
from app.geometry.load import file_format
from app.schemas import Confidence, Units

from .conftest import stl_bytes


# ---------------------------------------------------------- Requirement 1 ---

def test_binary_and_ascii_stl_load(cube10):
    for data in (stl_bytes(cube10), stl_bytes(cube10, ascii=True)):
        model = load_model("part.stl", data)
        assert model.source_format == "stl"
        assert len(model.mesh.faces) == 12
        assert not model.units_known


def test_obj_loads(cube10):
    data = cube10.export(file_type="obj").encode()
    assert len(load_model("part.obj", data).mesh.faces) == 12


def test_3mf_with_two_objects_is_combined(cube10):
    other = cube10.copy()
    other.apply_translation((30, 0, 0))
    scene = trimesh.Scene([cube10, other])
    data = scene.export(file_type="3mf")
    mesh = load_model("plate.3mf", data).mesh
    assert len(mesh.faces) == 24
    assert measure(mesh).bodies == 2


def test_step_extension_alias():
    assert file_format("bracket.STP") == "step"
    assert file_format("bracket.step") == "step"


@pytest.mark.parametrize("name", ["part.dwg", "part", "part.stl.zip", ""])
def test_unsupported_extension_lists_formats(name):
    with pytest.raises(UnsupportedFormat, match="STL, 3MF, OBJ or STEP"):
        file_format(name)


def test_wrong_contents_for_extension(cube10):
    with pytest.raises(CorruptFile):
        load_model("part.stl", b"this is not a mesh at all, just some text " * 10)
    with pytest.raises(CorruptFile):
        load_model("part.3mf", stl_bytes(cube10))
    with pytest.raises(CorruptFile):
        load_model("part.step", stl_bytes(cube10))


def test_empty_file():
    with pytest.raises(EmptyModel):
        load_model("part.stl", b"")


def test_size_limit_before_parsing(cube10):
    data = stl_bytes(cube10)
    with pytest.raises(TooLarge, match="limit"):
        load_model("part.stl", data, max_bytes=len(data) - 1)


def test_3mf_zip_without_mesh_is_refused():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", "no model here")
    with pytest.raises((CorruptFile, EmptyModel)):
        load_model("part.3mf", buf.getvalue())


def test_step_file_loads_in_mm():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    import tempfile, os

    box = BRepPrimAPI_MakeBox(20.0, 10.0, 5.0).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(box, STEPControl_AsIs)
    path = tempfile.mktemp(suffix=".step")
    assert writer.Write(path) == IFSelect_RetDone
    data = open(path, "rb").read()
    os.unlink(path)

    model = load_model("box.step", data)
    assert model.units_known
    stats = measure(repair(model.mesh)[0])
    assert np.allclose(sorted(stats.size), [5, 10, 20], atol=1e-3)
    assert stats.volume_mm3 == pytest.approx(1000, rel=1e-3)


# ---------------------------------------------------------- Requirement 2 ---

def test_repair_counts_duplicate_and_degenerate_faces(cube10):
    faces = np.vstack([cube10.faces, cube10.faces[:1], [[0, 0, 1]]])
    broken = trimesh.Trimesh(vertices=cube10.vertices, faces=faces, process=False)
    fixed, report = repair(broken)
    assert report.removed_duplicate_faces == 1
    assert report.removed_degenerate_faces == 1
    assert report.watertight
    assert len(fixed.faces) == 12


def test_repair_flips_inside_out_mesh(cube10):
    inverted = trimesh.Trimesh(vertices=cube10.vertices, faces=cube10.faces[:, ::-1], process=False)
    fixed, report = repair(inverted)
    assert report.flipped_normals
    assert fixed.volume > 0


def test_repair_fills_small_hole():
    sphere = trimesh.creation.icosphere(subdivisions=2, radius=10)
    holed = trimesh.Trimesh(vertices=sphere.vertices, faces=sphere.faces[1:], process=False)
    assert not holed.is_watertight
    fixed, report = repair(holed)
    assert report.filled_holes == 1
    assert report.watertight
    assert fixed.volume > 0


def test_large_opening_is_left_alone():
    # An open-topped box: one hole with a long boundary, wider than MAX_HOLE_EDGES after subdivision.
    tray = trimesh.creation.box(extents=(40, 40, 10)).subdivide().subdivide().subdivide()
    top = tray.face_normals[:, 2] > 0.9
    tray = trimesh.Trimesh(vertices=tray.vertices, faces=tray.faces[~top], process=True)
    fixed, report = repair(tray)
    assert report.filled_holes == 0
    assert not report.watertight
    assert measure(fixed).volume_approximate


def test_clean_mesh_report_is_empty(cube10):
    _, report = repair(cube10)
    assert not report.changed
    assert report.watertight


# ---------------------------------------------------------- Requirement 3 ---

def test_measure_cube(cube10):
    s = measure(cube10)
    assert s.size == pytest.approx((10, 10, 10))
    assert s.volume_mm3 == pytest.approx(1000)
    assert s.area_mm2 == pytest.approx(600)
    assert s.triangles == 12
    assert s.bodies == 1
    assert not s.volume_approximate


# ---------------------------------------------------------- Requirement 4 ---

@pytest.mark.parametrize("longest, unit, conf", [
    (20.0, Units.mm, Confidence.high),
    (5.0, Units.mm, Confidence.high),
    (400.0, Units.mm, Confidence.high),
    (2.0, Units.inch, Confidence.medium),
    (0.5, Units.inch, Confidence.medium),
    (0.2, Units.m, Confidence.medium),
    (900.0, Units.mm, Confidence.low),
])
def test_unit_bands(longest, unit, conf):
    g = guess_units((longest, longest / 2, longest / 4))
    assert g.unit == unit and g.confidence == conf
    assert g.reason


def test_inch_guess_mentions_tiny_mm_part():
    g = guess_units((2.0, 1.0, 1.0))
    assert g.scale_to_mm == pytest.approx(25.4)
    assert "tiny part in millimetres" in g.reason


def test_step_units_are_known():
    assert guess_units((2.0, 1.0, 1.0), units_known=True).unit == Units.mm


def test_guess_never_rescales(cube10):
    before = cube10.vertices.copy()
    guess_units(tuple(cube10.extents))
    assert np.array_equal(before, cube10.vertices)


# ---------------------------------------------------------- Requirement 5 ---

def test_placed_sits_on_bed_and_is_centred(cube10):
    moved = cube10.copy()
    moved.apply_translation((100, -50, 30))
    p = placed(moved)
    low, high = p.bounds
    assert low[2] == pytest.approx(0)
    assert (low[0] + high[0]) / 2 == pytest.approx(0)
    assert (low[1] + high[1]) / 2 == pytest.approx(0)


def test_placed_does_not_mutate_stored_mesh(cube10):
    before = cube10.vertices.copy()
    placed(cube10, [[1, 0, 0], [0, 0, -1], [0, 1, 0]])
    assert np.array_equal(before, cube10.vertices)


@pytest.mark.parametrize("bad", [
    [[1, 0, 0], [0, 1, 0], [0, 0, -1]],          # mirror
    [[2, 0, 0], [0, 1, 0], [0, 0, 1]],           # stretch
    [[1, 0], [0, 1]],                             # wrong shape
    [["a", 0, 0], [0, 1, 0], [0, 0, 1]],         # not numbers
])
def test_bad_rotations_refused(bad):
    with pytest.raises(BadRotation):
        check_rotation(bad)


def test_rotation_turns_tall_part_on_its_side():
    pin = trimesh.creation.box(extents=(5, 5, 50))
    lying = placed(pin, [[1, 0, 0], [0, 0, -1], [0, 1, 0]])
    assert lying.extents[2] == pytest.approx(5)


# ---------------------------------------------------------- Requirement 6 ---

def test_scale_from_inches(cube10):
    s = measure(scaled(cube10, 25.4))
    assert s.size[0] == pytest.approx(254)


@pytest.mark.parametrize("bad", [0, -1, float("nan"), float("inf")])
def test_bad_scale_refused(cube10, bad):
    with pytest.raises(BadScale):
        scaled(cube10, bad)
