"""Spec 08 A: undo."""
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app import services
from app.agent.tools import run_tool

from .conftest import SAMPLES, stl_bytes
from .test_api import anon, client, fresh, job_of  # noqa: F401  (fixtures)


def patch(client, job, changes):
    r = client.patch(f"/api/jobs/{job['job_id']}/settings", json={"version": job["version"], "changes": changes})
    assert r.status_code == 200, r.text
    return r.json()


def undo(client, job, status=200):
    r = client.post(f"/api/jobs/{job['job_id']}/undo", json={"version": job["version"]})
    assert r.status_code == status, r.text
    return r.json()


def test_undo_a_settings_change(client):
    job = job_of(client)
    assert job["undo_label"] is None
    changed = patch(client, job, {"infill_percent": 40, "walls": 4})
    assert changed["undo_label"] == "infill 40%, walls 4"
    back = undo(client, changed)
    assert back["settings"] == job["settings"] and back["undo_label"] is None
    assert back["settings_hash"] == job["settings_hash"]  # the old results are current again
    assert "risks" not in back["stale"]


def test_each_kind_of_change_is_labelled_and_undoable(client):
    job = job_of(client, "04_tall_pin.stl")
    start = job["settings"]
    job = client.patch(f"/api/jobs/{job['job_id']}/context",
                       json={"version": job["version"], "context": {"use": "load_bearing"}}).json()
    assert job["undo_label"] == "what the part is for"
    job = client.post(f"/api/jobs/{job['job_id']}/recommend").json()
    assert job["undo_label"] == "recommended settings"
    best = client.get(f"/api/jobs/{job['job_id']}/orientations").json()[0]
    job = client.get(f"/api/jobs/{job['job_id']}").json()
    job = patch(client, job, {"rotation": best["rotation"]})
    assert job["undo_label"] == "turning the part"
    for label in ("turning the part", "recommended settings", "what the part is for"):
        assert job["undo_label"] == label
        job = undo(client, job)
    assert job["settings"] == start and job["context"]["use"] is None and job["undo_label"] is None


def test_unchanged_settings_add_no_entry(client):
    job = job_of(client)
    same = patch(client, job, {"infill_percent": job["settings"]["infill_percent"]})
    assert same["undo_label"] is None


def test_undo_a_scale_restores_the_mesh(client, fresh):
    job = job_of(client, "08_designed_in_inches.stl")
    scaled = client.post(f"/api/jobs/{job['job_id']}/scale", json={"version": job["version"], "factor": 25.4}).json()
    assert scaled["stats"]["size"][0] == pytest.approx(50.8, abs=0.01) and scaled["undo_label"] == "scaling by 25.4"
    back = undo(client, scaled)
    assert back["stats"]["size"][0] == pytest.approx(2.0, abs=0.001)
    assert back["model_key"] == job["model_key"] and back["units"]["unit"] == "inch"
    assert any(r["type"] == "units" for r in back["results"]["risks"]["risks"])
    assert not (fresh / "jobs" / job["job_id"] / "undo" / "1").exists()  # the backup is removed once used


def test_only_the_last_20_are_kept_and_old_backups_go(client, fresh):
    job = job_of(client, "08_designed_in_inches.stl")
    job = client.post(f"/api/jobs/{job['job_id']}/scale", json={"version": job["version"], "factor": 2}).json()
    for i in range(21):
        job = patch(client, job, {"infill_percent": 20 + i})
    assert len(job["undo"]) == 20
    assert not (fresh / "jobs" / job["job_id"] / "undo" / "1").exists()  # the scale's backup fell off the end
    for _ in range(20):
        job = undo(client, job)
    # 22 changes were made; the oldest two (the scale and infill 20%) fell off, so this is as far back as it goes.
    assert job["settings"]["infill_percent"] == 20 and job["undo_label"] is None
    assert job["stats"]["size"][0] == pytest.approx(4.0, abs=0.001)  # still scaled
    assert undo(client, job, status=400)["detail"] == "There is nothing to undo."


def test_undo_needs_the_current_version(client):
    job = job_of(client)
    changed = patch(client, job, {"walls": 3})
    undo(client, job, status=409)
    assert undo(client, changed)["settings"]["walls"] == 2


def test_assistant_can_undo(client):
    job = job_of(client)
    patch(client, job, {"walls": 5})
    ws = services.workspace_for_token(client.headers["Authorization"].split()[1])
    out = run_tool(ws, job["job_id"], "undo_last_change", {})
    assert not out.is_error and out.summary == "Undid walls 5" and out.changed
    assert run_tool(ws, job["job_id"], "undo_last_change", {}).is_error


changes = st.sampled_from([
    {"infill_percent": 30}, {"infill_percent": 5}, {"walls": 4}, {"supports": "everywhere"}, {"adhesion": "brim"},
    {"material_id": "petg"}, {"printer_id": "bambu_x1c"}, {"layer_mm": 0.12}, {"top_layers": 7},
    {"rotation": [[1, 0, 0], [0, 0, -1], [0, 1, 0]]},
])


@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.lists(changes, min_size=1, max_size=8))
def test_undoing_every_change_restores_the_start(fresh, sequence):
    ws, _ = services.db.create_workspace()
    job = services.upload(ws, "cube.stl", stl_bytes(SAMPLES["01_calibration_cube.stl"][0]()))
    start = job.model_dump(include={"settings", "context", "settings_reviewed", "material_chosen"})
    for c in sequence:
        job = services.update_settings(ws, job.job_id, c, job.version)
    while job.undo:
        job = services.undo(ws, job.job_id, job.version)
    assert job.model_dump(include={"settings", "context", "settings_reviewed", "material_chosen"}) == start
