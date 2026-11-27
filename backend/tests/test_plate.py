"""Spec 08 D: several parts on one plate."""
import json

import numpy as np
import pytest
import trimesh
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app import services
from app.agent.tools import run_tool
from app.jobs import Job, Part
from app.limits import limiter
from app.planning.plate import GAP_MM, PlatePart, Rect, arrange, plate_checks
from app.planning.toolpath import Toolpath

from .conftest import SAMPLES, stl_bytes
from .test_api import anon, client, fresh, job_of  # noqa: F401  (fixtures)

BED = (220.0, 220.0)


def add(client, job, name="02_overhang_wedge.stl", mesh=None, status=200):
    data = stl_bytes(mesh if mesh is not None else SAMPLES[name][0]())
    r = client.post(f"/api/jobs/{job['job_id']}/parts", files={"file": (name, data, "application/octet-stream")},
                    data={"version": str(job["version"])})
    assert r.status_code == status, r.text
    return r.json()


def patch_part(client, job, pid, status=200, **body):
    r = client.patch(f"/api/jobs/{job['job_id']}/parts/{pid}", json={"version": job["version"], **body})
    assert r.status_code == status, r.text
    return r.json()


def post(client, job, path, status=200, **body):
    r = client.post(f"/api/jobs/{job['job_id']}{path}", json={"version": job["version"], **body})
    assert r.status_code == status, r.text
    return r.json()


def rects(job):
    out = []
    for p in job["parts"]:
        size = footprint_of(job, p)
        out += [(p["part_id"], k, Rect.at(tuple(pos), size)) for k, pos in enumerate(p["positions"])]
    return out


def footprint_of(job, part):
    clean = Job.model_validate({k: v for k, v in job.items() if k not in ("stale", "readiness", "undo_label")})
    return services._footprint(clean, Part.model_validate(part))


def kinds(job):
    return [r["type"] for r in job["results"]["risks"]["risks"]]


def apart(a: Rect, b: Rect, gap: float) -> bool:
    return not a.hits(b, gap - 1e-6)


def on_bed(r: Rect, bed=BED) -> bool:
    return r.x0 >= -bed[0] / 2 - 1e-6 and r.x1 <= bed[0] / 2 + 1e-6 and r.y0 >= -bed[1] / 2 - 1e-6 \
        and r.y1 <= bed[1] / 2 + 1e-6


# ------------------------------------------------------------- arrange (D3, D4) ---

def test_one_copy_sits_at_the_bed_centre():
    assert arrange([(20, 20)], [[(50, 50)]], [[False]], BED) == [[(0.0, 0.0)]]


def test_copies_are_spaced_with_the_gap_and_centred():
    spots = arrange([(40, 30), (20, 20)], [[(0, 0)] * 3, [(0, 0)] * 2], [[False] * 3, [False] * 2], BED)
    placed = [Rect.at(p, s) for s, ps in zip([(40, 30), (20, 20)], spots) for p in ps]
    for i, a in enumerate(placed):
        assert on_bed(a)
        for b in placed[i + 1:]:
            assert apart(a, b, GAP_MM)
    lo = min(r.x0 for r in placed), min(r.y0 for r in placed)
    hi = max(r.x1 for r in placed), max(r.y1 for r in placed)
    assert (lo[0] + hi[0]) / 2 == pytest.approx(0, abs=1e-3) and (lo[1] + hi[1]) / 2 == pytest.approx(0, abs=1e-3)


def test_a_copy_moved_by_hand_keeps_its_spot_and_the_others_avoid_it():
    spots = arrange([(30, 30)], [[(-80, -80), (0, 0), (0, 0)]], [[True, False, False]], BED)
    assert spots[0][0] == (-80, -80)
    pinned = Rect.at(spots[0][0], (30, 30))
    for pos in spots[0][1:]:
        assert apart(Rect.at(pos, (30, 30)), pinned, GAP_MM)


def test_copies_that_do_not_fit_go_past_the_bed_and_are_reported():
    spots = arrange([(100, 100)], [[(0, 0)] * 6], [[False] * 6], BED)
    report = plate_checks([PlatePart("p0", "Block", (100, 100), spots[0])], BED)
    assert [r.type.value for r in report] == ["plate_outside"]
    assert report[0].severity.value == "critical" and report[0].metrics["copies_off"] == 2


sizes = st.tuples(st.floats(1, 120), st.floats(1, 120))


@settings(max_examples=150, deadline=None)
@given(st.lists(st.tuples(sizes, st.integers(1, 6)), min_size=1, max_size=6))
def test_property_arranged_copies_never_overlap(items):
    """Whatever the sizes, arranged copies are at least the gap apart (even the ones that do not fit)."""
    size_list = [s for s, _ in items]
    spots = arrange(size_list, [[(0, 0)] * n for _, n in items], [[False] * n for _, n in items], BED)
    placed = [Rect.at(p, s) for s, ps in zip(size_list, spots) for p in ps]
    for i, a in enumerate(placed):
        for b in placed[i + 1:]:
            assert apart(a, b, GAP_MM)


@settings(max_examples=150, deadline=None)
@given(st.lists(st.tuples(st.tuples(st.floats(1, 30), st.floats(1, 30)), st.integers(1, 6)), min_size=1,
                max_size=6).filter(lambda items: sum(n for _, n in items) <= 36),
       st.lists(st.tuples(st.floats(-60, 60), st.floats(-60, 60)), max_size=2))
def test_property_copies_that_fit_stay_on_the_bed_and_clear_of_pinned_ones(items, pins):
    """Up to 36 copies of at most 30 mm fit on a 220 mm bed (6 rows of 6, with gaps), so arrange keeps every one
    on the bed. Pinned 20 mm copies near the middle can push some off; the rest still never touch them."""
    size_list = [s for s, _ in items]
    if pins:
        size_list.append((20.0, 20.0))
    positions = [[(0, 0)] * n for _, n in items] + ([list(pins)] if pins else [])
    pinned = [[False] * n for _, n in items] + ([[True] * len(pins)] if pins else [])
    spots = arrange(size_list, positions, pinned, BED)
    fixed = [Rect.at(p, (20.0, 20.0)) for p in pins]
    free = [Rect.at(p, s) for s, ps in zip(size_list[:len(items)], spots[:len(items)]) for p in ps]
    if pins:
        assert spots[-1] == list(pins)
    for r in free:
        if not pins:
            assert on_bed(r)
        for f in fixed:
            assert apart(r, f, GAP_MM)


# -------------------------------------------------------------- plate checks (D6) ---

def test_overlapping_copies_are_critical_and_name_both_parts():
    found = plate_checks([PlatePart("p0", "Cube", (20, 20), [(0, 0)]), PlatePart("p1", "Wedge", (30, 10), [(10, 0)])],
                         BED)
    assert [r.type.value for r in found] == ["plate_overlap"]
    assert found[0].severity.value == "critical" and "Cube and Wedge" in found[0].title


def test_touching_but_not_overlapping_is_fine():
    assert plate_checks([PlatePart("p0", "Cube", (20, 20), [(0, 0), (20, 0)])], BED) == []


def test_a_part_too_big_for_the_bed_is_left_to_the_size_check():
    assert plate_checks([PlatePart("p0", "Huge", (300, 20), [(0, 0)])], BED) == []


# ------------------------------------------------------------- parts on the API ---

def test_old_single_part_jobs_load_as_part_p0(client):
    job = job_of(client)
    path = services.store.path(job["job_id"], "job.json")
    raw = json.loads(path.read_text())
    for k in ("parts", "selected", "next_part"):
        raw.pop(k)
    path.write_text(json.dumps(raw))
    again = client.get(f"/api/jobs/{job['job_id']}").json()
    assert [p["part_id"] for p in again["parts"]] == ["p0"] and again["selected"] == "p0"
    assert again["parts"][0]["model_key"] == job["model_key"] and again["parts"][0]["positions"] == [[0.0, 0.0]]
    assert again["settings_hash"] == job["settings_hash"] and "risks" not in again["stale"]


def test_adding_a_part_arranges_the_plate_and_checks_each_part(client):
    job = job_of(client)
    assert job["results"]["risks"]["risks"] == [] or all(r["part_id"] == "p0" for r in job["results"]["risks"]["risks"])
    two = add(client, job)
    assert [p["part_id"] for p in two["parts"]] == ["p0", "p1"] and two["selected"] == "p1"
    assert two["name"] == job["name"] and two["parts"][1]["name"] == "02 overhang wedge"
    assert two["stats"]["size"] == two["parts"][1]["stats"]["size"]  # the top level mirrors the selected part
    placed = rects(two)
    assert apart(placed[0][2], placed[1][2], GAP_MM) and all(on_bed(r) for _, _, r in placed)
    wedge = [r for r in two["results"]["risks"]["risks"] if r["part_id"] == "p1"]
    assert wedge and all(r["id"].startswith("p1-") and r["title"].startswith("02 overhang wedge: ") for r in wedge)
    assert "plate_overlap" not in kinds(two) and two["undo_label"] == "adding 02 overhang wedge"


def test_selecting_a_part_changes_what_the_cards_act_on_but_not_the_results(client):
    two = add(client, job_of(client))
    back = post(client, two, "/parts/p0/select")
    assert back["selected"] == "p0" and back["stats"]["size"] == two["parts"][0]["stats"]["size"]
    assert back["settings_hash"] == two["settings_hash"] and back["undo_label"] == two["undo_label"]
    turned = client.patch(f"/api/jobs/{back['job_id']}/settings", json={
        "version": back["version"], "changes": {"rotation": [[1, 0, 0], [0, 0, -1], [0, 1, 0]]}}).json()
    assert turned["parts"][0]["rotation"] == [[1, 0, 0], [0, 0, -1], [0, 1, 0]]
    assert turned["parts"][1]["rotation"] == two["parts"][1]["rotation"]
    assert turned["undo_label"] == "turning 01 calibration cube"


def test_copies_rename_and_limits(client):
    job = job_of(client)
    four = patch_part(client, job, "p0", copies=4)
    assert len(four["parts"][0]["positions"]) == 4 and four["undo_label"] == "4 copies of 01 calibration cube"
    placed = rects(four)
    assert all(apart(a, b, GAP_MM) for i, (_, _, a) in enumerate(placed) for _, _, b in placed[i + 1:])
    named = patch_part(client, four, "p0", name="Cube")
    assert named["parts"][0]["name"] == "Cube" and named["name"] == "Cube"  # one part: the job takes its name
    patch_part(client, named, "p0", status=422, copies=51)
    patch_part(client, named, "p9", status=404, copies=2)


def test_a_plate_holds_at_most_twelve_parts(client, monkeypatch):
    monkeypatch.setattr(services, "MAX_PARTS", 2)
    two = add(client, job_of(client))
    r = client.post(f"/api/jobs/{two['job_id']}/parts", data={"version": str(two["version"])},
                    files={"file": ("x.stl", stl_bytes(SAMPLES["01_calibration_cube.stl"][0]()), "model/stl")})
    assert r.status_code == 400 and "up to 2 parts" in r.json()["detail"]


def test_moving_a_copy_onto_another_is_critical_until_arranged(client):
    two = add(client, job_of(client))
    target = two["parts"][0]["positions"][0]
    moved = post(client, two, "/parts/p1/move", index=0, x=target[0] + 3, y=target[1])
    assert moved["parts"][1]["positions"][0] == [target[0] + 3, target[1]] and moved["parts"][1]["pinned"] == [True]
    assert "plate_overlap" in kinds(moved) and not moved["readiness"]["ready"]
    assert moved["undo_label"] == "moving 02 overhang wedge"
    # Arranging again keeps the hand-placed copy only when asked to keep it: Arrange moves everything.
    fixed = post(client, moved, "/arrange")
    assert "plate_overlap" not in kinds(fixed) and fixed["parts"][1]["pinned"] == [False]
    assert fixed["undo_label"] == "arranging the plate"
    again = post(client, fixed, "/undo")
    assert "plate_overlap" in kinds(again)
    off = post(client, again, "/parts/p0/move", index=0, x=105, y=0)
    assert "plate_outside" in kinds(off)
    post(client, off, "/parts/p0/move", status=400, index=0, x=1e6, y=0)
    post(client, off, "/parts/p0/move", status=400, index=3, x=0, y=0)


def test_a_hand_placed_copy_keeps_its_spot_when_copies_are_added(client):
    job = job_of(client)
    moved = post(client, job, "/parts/p0/move", index=0, x=-80, y=-80)
    more = patch_part(client, moved, "p0", copies=3)
    assert more["parts"][0]["positions"][0] == [-80, -80]
    assert "plate_overlap" not in kinds(more)


def test_removing_a_part_and_undo_brings_it_back(client):
    two = add(client, job_of(client))
    one = client.delete(f"/api/jobs/{two['job_id']}/parts/p1", params={"version": two["version"]}).json()
    assert [p["part_id"] for p in one["parts"]] == ["p0"] and one["selected"] == "p0"
    assert one["parts"][0]["positions"] == [[0.0, 0.0]]  # arranged again: back to the centre
    assert one["undo_label"] == "removing 02 overhang wedge"
    r = client.delete(f"/api/jobs/{two['job_id']}/parts/p0", params={"version": one["version"]})
    assert r.status_code == 400 and "at least one part" in r.json()["detail"]
    back = post(client, one, "/undo")
    assert [p["part_id"] for p in back["parts"]] == ["p0", "p1"] and back["selected"] == "p1"
    assert client.get(f"/api/jobs/{back['job_id']}/parts/p1/mesh").status_code == 200
    first = post(client, back, "/undo")  # undo the add as well
    assert [p["part_id"] for p in first["parts"]] == ["p0"]
    three = add(client, first)  # a new part never reuses an old id
    assert three["parts"][1]["part_id"] == "p2"


def test_each_part_mesh_can_be_downloaded(client):
    two = add(client, job_of(client))
    a = client.get(f"/api/jobs/{two['job_id']}/parts/p0/mesh").content
    b = client.get(f"/api/jobs/{two['job_id']}/parts/p1/mesh").content
    assert a != b and client.get(f"/api/jobs/{two['job_id']}/mesh").content == b  # /mesh: the selected part
    assert client.get(f"/api/jobs/{two['job_id']}/parts/zz/mesh").status_code == 404


def test_cut_keep_both_puts_the_other_piece_on_the_plate(client):
    job = job_of(client)
    volume = job["stats"]["volume_mm3"]
    both = client.post(f"/api/jobs/{job['job_id']}/cut", json={
        "version": job["version"], "axis": "z", "position_mm": 8, "keep": "both"}).json()
    assert [p["name"] for p in both["parts"]] == ["01 calibration cube (bottom)", "01 calibration cube (top)"]
    assert sum(p["stats"]["volume_mm3"] for p in both["parts"]) == pytest.approx(volume, rel=1e-3)
    assert "plate_overlap" not in kinds(both) and both["undo_label"] == "cutting 01 calibration cube in two"
    back = post(client, both, "/undo")
    assert len(back["parts"]) == 1 and back["model_key"] == job["model_key"]


def test_slicing_the_plate_gives_each_part_its_share(client):
    job = job_of(client)
    two = add(client, patch_part(client, job, "p0", copies=2))
    sliced = client.post(f"/api/jobs/{two['job_id']}/slice").json()
    est = sliced["results"]["estimate"]
    assert est["source"] == "slicer" and [p["part_id"] for p in est["parts"]] == ["p0", "p1"]
    assert est["parts"][0]["copies"] == 2
    assert sum(p["filament_g"] for p in est["parts"]) == pytest.approx(est["filament_g"], abs=0.05)
    assert sum(p["time_s"] for p in est["parts"]) == pytest.approx(est["time_s"], abs=1)
    assert all(p["filament_g"] > 0 for p in est["parts"])
    # The G-code has every copy at its own spot: the moves cover each footprint on the bed.
    path = Toolpath.from_bytes(client.get(f"/api/jobs/{two['job_id']}/toolpath").content)
    seg = np.asarray(path.segments)
    for _, _, r in rects(sliced):
        cx, cy = (r.x0 + r.x1) / 2 + BED[0] / 2, (r.y0 + r.y1) / 2 + BED[1] / 2
        near = (np.abs(seg[:, 0] - cx) < (r.x1 - r.x0) / 2) & (np.abs(seg[:, 1] - cy) < (r.y1 - r.y0) / 2)
        assert near.any()


def test_moving_a_copy_makes_the_estimate_stale(client):
    job = job_of(client)
    sliced = client.post(f"/api/jobs/{job['job_id']}/slice").json()
    moved = post(client, sliced, "/parts/p0/move", index=0, x=20, y=0)
    assert "estimate" in moved["stale"] and "risks" not in moved["stale"]


def test_assistant_tools_for_the_plate(client):
    job = job_of(client)
    ws = services.workspace_for_token(client.headers["Authorization"].split()[1])
    out = run_tool(ws, job["job_id"], "set_copies", {"part_id": "p0", "copies": 3})
    assert not out.is_error and out.changed and "3 copies" in out.summary
    plate = run_tool(ws, job["job_id"], "get_plate", {})
    assert plate.result["parts"][0]["copies"] == 3 and plate.result["plate_problems"] == []
    arranged = run_tool(ws, job["job_id"], "arrange_plate", {})
    assert not arranged.is_error
    bad = run_tool(ws, job["job_id"], "set_copies", {"part_id": "p7", "copies": 2})
    assert bad.is_error


@settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.lists(st.sampled_from(["add", "copies", "move", "arrange", "remove", "select", "turn"]), min_size=1,
                max_size=5))
def test_property_undo_after_plate_changes_restores_the_start(fresh, steps):
    limiter.reset()
    ws, _ = services.db.create_workspace()
    job = services.upload(ws, "cube.stl", stl_bytes(SAMPLES["01_calibration_cube.stl"][0]()))
    start = job.model_dump(include={"parts", "selected", "settings", "settings_hash"})
    for n, step in enumerate(steps):
        last = job.parts[-1]
        if step == "add" and len(job.parts) < 3:
            job = services.add_part(ws, job.job_id, f"box{n}.stl",
                                    stl_bytes(trimesh.creation.box(extents=(10 + n, 12, 8))), job.version)
        elif step == "copies":
            job = services.update_part(ws, job.job_id, last.part_id, job.version, copies=last.copies % 3 + 1)
        elif step == "move":
            job = services.move_copy(ws, job.job_id, last.part_id, 0, -30.0 + n, 40.0, job.version)
        elif step == "arrange":
            job = services.arrange_plate(ws, job.job_id, job.version)
        elif step == "remove" and len(job.parts) > 1:
            job = services.remove_part(ws, job.job_id, last.part_id, job.version)
        elif step == "select":
            job = services.select_part(ws, job.job_id, job.parts[0].part_id, job.version)
        elif step == "turn":
            job = services.update_settings(ws, job.job_id, {"rotation": [[1, 0, 0], [0, 0, -1], [0, 1, 0]]},
                                           job.version)
    while job.undo:
        job = services.undo(ws, job.job_id, job.version)
    assert job.model_dump(include={"parts", "selected", "settings", "settings_hash"}) == start
