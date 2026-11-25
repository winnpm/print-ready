"""Property-based tests for spec 02: rules the risk engine must follow for any input."""
import numpy as np
import trimesh
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy.spatial.transform import Rotation

from app.risks import analyze
from app.schemas import RiskType, Severity

from .conftest import SAMPLES

FAST = settings(max_examples=25, deadline=None)

# The 24 rotations that map a box onto itself: every face down, every way round.
BOX_ROTATIONS = [m for m in Rotation.create_group("O").as_matrix()]

box_sizes = st.tuples(*[st.floats(5, 60, allow_nan=False)] * 3)
turns = st.floats(0, 360, allow_nan=False)
sample_names = st.sampled_from(sorted(n for n in SAMPLES if n != "09_too_big.stl"))
rotations = st.lists(st.floats(-1, 1, allow_nan=False), min_size=4, max_size=4).filter(
    lambda q: np.linalg.norm(q) > 1e-3).map(lambda q: Rotation.from_quat(q).as_matrix())

_ORDER = {Severity.critical: 0, Severity.warning: 1, Severity.info: 2}


def _types(report, skip=()):
    return {r.type for r in report.risks if r.type not in skip}


@FAST
@given(box_sizes, st.sampled_from(range(24)))
def test_a_box_never_overhangs_bridges_or_is_thin(size, k):
    report = analyze(trimesh.creation.box(extents=size), BOX_ROTATIONS[k])
    assert not _types(report) & {RiskType.overhang, RiskType.bridge, RiskType.thin_wall}


@FAST
@given(sample_names, turns)
def test_turning_about_vertical_keeps_the_risk_types(name, degrees):
    mesh = SAMPLES[name][0]()
    turn = Rotation.from_euler("z", degrees, degrees=True).as_matrix()
    skip = {RiskType.build_volume}
    assert _types(analyze(mesh, turn), skip) == _types(analyze(mesh), skip)


@FAST
@given(sample_names, rotations)
def test_ids_are_stable_and_risks_sorted(name, r):
    mesh = SAMPLES[name][0]()
    first, second = analyze(mesh, r), analyze(mesh, r)
    assert [x.id for x in first.risks] == [x.id for x in second.risks]
    ranks = [_ORDER[x.severity] for x in first.risks]
    assert ranks == sorted(ranks)
    assert len({x.id for x in first.risks}) == len(first.risks)


@FAST
@given(sample_names, rotations)
def test_face_indices_point_at_real_faces(name, r):
    mesh = SAMPLES[name][0]()
    for risk in analyze(mesh, r).risks:
        assert all(0 <= f < len(mesh.faces) for f in risk.face_indices)
