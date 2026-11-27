"""Spec 08 C: the cut tool."""
import numpy as np
import pytest
import trimesh
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy.spatial.transform import Rotation

from app.geometry import measure, placed
from app.geometry.cut import BadCut, cut, plane_range

from .conftest import SAMPLES
from .test_api import anon, client, fresh, job_of  # noqa: F401  (fixtures)

PARTS = {"box": trimesh.creation.box(extents=(30, 20, 10)),
         "wedge": SAMPLES["02_overhang_wedge.stl"][0](),
         "ball": trimesh.creation.icosphere(subdivisions=2, radius=12)}
rotations = st.lists(st.floats(-1, 1, allow_nan=False), min_size=4, max_size=4).filter(
    lambda q: np.linalg.norm(q) > 1e-3).map(lambda q: Rotation.from_quat(q).as_matrix())


# ------------------------------------------------------- Requirements C1, C2 ---

def test_cutting_a_box_in_print_position():
    box = PARTS["box"]
    pieces = cut(box, np.eye(3), "z", 4.0)  # placed box spans z 0 to 10
    assert pieces.lower.is_watertight and pieces.upper.is_watertight
    assert placed(pieces.lower).extents[2] == pytest.approx(4.0, abs=1e-4)
    assert placed(pieces.upper).extents[2] == pytest.approx(6.0, abs=1e-4)
    assert pieces.cut_area_mm2 == pytest.approx(600, rel=1e-4)


def test_the_plane_follows_the_print_position():
    # The box turned on its side: "height" in print position is the box's 20 mm side.
    on_side = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]
    lo, hi = plane_range(PARTS["box"], on_side, "z")
    assert hi - lo == pytest.approx(20, abs=1e-6)
    pieces = cut(PARTS["box"], on_side, "z", lo + 5)
    assert placed(pieces.lower, on_side).extents[2] == pytest.approx(5, abs=1e-4)


@settings(max_examples=40, deadline=None)
@given(st.sampled_from(sorted(PARTS)), rotations, st.sampled_from("xyz"), st.floats(0.15, 0.85))
def test_the_pieces_add_up_to_the_part(name, r, axis, share):
    mesh = PARTS[name]
    lo, hi = plane_range(mesh, r, axis)
    pieces = cut(mesh, r, axis, lo + share * (hi - lo))
    assert pieces.lower.is_watertight and pieces.upper.is_watertight
    total = measure(pieces.lower).volume_mm3 + measure(pieces.upper).volume_mm3
    assert total == pytest.approx(measure(mesh).volume_mm3, rel=2e-3)
    # The lower piece reaches from the part's edge to the plane (placing it again re-centres it, so compare widths).
    a = "xyz".index(axis)
    assert np.ptp(pieces.lower.vertices @ pieces.normal) == pytest.approx(share * (hi - lo), abs=1e-3)
    assert placed(pieces.lower, r).extents[a] == pytest.approx(share * (hi - lo), abs=1e-3)


# ------------------------------------------------------- Requirement C6 ---

@pytest.mark.parametrize("position", [-1.0, 0.0, 10.0, 25.0])
def test_a_plane_that_misses_is_refused(position):
    with pytest.raises(BadCut, match="does not cut through"):
        cut(PARTS["box"], np.eye(3), "z", position)


def test_bad_axis():
    with pytest.raises(BadCut):
        cut(PARTS["box"], np.eye(3), "w", 5)


# ------------------------------------------------------- Requirements C3-C5 ---

def post_cut(client, job, axis, position, keep):
    return client.post(f"/api/jobs/{job['job_id']}/cut",
                       json={"version": job["version"], "axis": axis, "position_mm": position, "keep": keep})


def test_cut_a_too_big_part_to_fit(client):
    job = job_of(client, "09_too_big.stl")  # 300 mm long, the generic bed is 220
    assert any(r["type"] == "build_volume" for r in job["results"]["risks"]["risks"])
    rng = client.get(f"/api/jobs/{job['job_id']}/cut").json()
    assert rng["x"] == pytest.approx([-150, 150], abs=0.01)
    r = post_cut(client, job, "x", 0, "lower")
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["stats"]["size"][0] == pytest.approx(150, abs=0.01)
    assert not any(r["type"] == "build_volume" for r in after["results"]["risks"]["risks"])
    assert after["undo_label"] == "cutting off the right"


def test_a_side_cut_stands_the_piece_on_its_cut_face():
    """Cutting a tall pin down its length: the cut face (6 x 60) is a much better base than the 6 x 6 end."""
    from app import services
    from app.db import Database
    pin = SAMPLES["04_tall_pin.stl"][0]()
    pieces = cut(pin, np.eye(3), "x", 0.0)
    assert pieces.cut_area_mm2 == pytest.approx(360, rel=1e-3)
    assert services._base_area(pieces.lower, np.eye(3), 0.2) == pytest.approx(18, rel=1e-3)


def test_cut_turns_the_piece_and_undo_restores_everything(client):
    job = job_of(client, "04_tall_pin.stl")
    after = post_cut(client, job, "x", 0, "upper").json()
    assert after["stats"]["size"] == pytest.approx([3, 6, 60], abs=0.01)
    lying = np.asarray(after["settings"]["rotation"])
    assert not np.allclose(lying, np.eye(3))  # stood on its cut face
    assert not any(r["type"] == "tipping" for r in after["results"]["risks"]["risks"])
    back = client.post(f"/api/jobs/{job['job_id']}/undo", json={"version": after["version"]}).json()
    assert back["stats"]["size"] == pytest.approx([6, 6, 60], abs=0.01)
    assert np.allclose(back["settings"]["rotation"], np.eye(3)) and back["model_key"] == job["model_key"]


def test_cut_messages(client):
    job = job_of(client)
    r = post_cut(client, job, "z", 50, "lower")
    assert r.status_code == 400 and "between" in r.json()["detail"]
    r = post_cut(client, job, "z", 10, "both")
    assert r.status_code == 400 and "several parts" in r.json()["detail"]
    r = post_cut(client, {"job_id": job["job_id"], "version": 99}, "z", 10, "lower")
    assert r.status_code == 409
