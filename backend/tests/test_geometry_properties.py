"""Property-based tests for spec 01: rules that must hold for every input, checked with Hypothesis."""
import numpy as np
import trimesh
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy.spatial.transform import Rotation

from app.geometry import check_rotation, measure, placed, repair, scaled

PARTS = {
    "box": trimesh.creation.box(extents=(30, 12, 7)),
    "cylinder": trimesh.creation.cylinder(radius=6, height=40, sections=48),
    "sphere": trimesh.creation.icosphere(subdivisions=2, radius=9),
    "annulus": trimesh.creation.annulus(r_min=4, r_max=10, height=6, sections=48),
}

part_names = st.sampled_from(sorted(PARTS))
rotations = st.lists(st.floats(-1, 1, allow_nan=False), min_size=4, max_size=4).filter(
    lambda q: np.linalg.norm(q) > 1e-3
).map(lambda q: Rotation.from_quat(q).as_matrix())
factors = st.floats(min_value=0.01, max_value=100, allow_nan=False, allow_infinity=False)

FAST = settings(max_examples=60, deadline=None)


@FAST
@given(part_names, rotations)
def test_rotation_preserves_volume_and_area(name, r):
    mesh = PARTS[name]
    before, after = measure(mesh), measure(placed(mesh, r))
    assert np.isclose(after.volume_mm3, before.volume_mm3, rtol=1e-9)
    assert np.isclose(after.area_mm2, before.area_mm2, rtol=1e-9)
    assert after.bodies == before.bodies


@FAST
@given(part_names, rotations)
def test_placed_part_rests_on_bed_centred(name, r):
    low, high = placed(PARTS[name], r).bounds
    assert abs(low[2]) < 1e-9
    assert abs(low[0] + high[0]) < 1e-9
    assert abs(low[1] + high[1]) < 1e-9


@FAST
@given(part_names, rotations)
def test_placing_twice_with_identity_changes_nothing(name, r):
    once = placed(PARTS[name], r)
    twice = placed(once)
    assert np.allclose(once.vertices, twice.vertices, atol=1e-9)


@FAST
@given(rotations)
def test_generated_rotations_are_accepted(r):
    check_rotation(r)


@FAST
@given(part_names, factors)
def test_scaling_cubes_volume_and_squares_area(name, k):
    mesh = PARTS[name]
    before, after = measure(mesh), measure(scaled(mesh, k))
    assert np.isclose(after.volume_mm3, before.volume_mm3 * k**3, rtol=1e-9)
    assert np.isclose(after.area_mm2, before.area_mm2 * k**2, rtol=1e-9)


@FAST
@given(part_names, rotations)
def test_repair_is_idempotent(name, r):
    once, _ = repair(placed(PARTS[name], r))
    twice, report = repair(once)
    assert not report.changed
    assert len(twice.faces) == len(once.faces)
