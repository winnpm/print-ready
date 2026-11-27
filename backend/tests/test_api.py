"""Spec 04: the HTTP API, workspaces and the job store."""
import dataclasses
import time

import numpy as np
import pytest
import trimesh
from fastapi.testclient import TestClient

from app import db as dbmod
from app import services
from app import store as storemod
from app.limits import limiter
from app.main import app
from app.store import read_view_bytes
from app.planning.toolpath import Toolpath

from .conftest import SAMPLES, stl_bytes


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """A clean database and job store for each test."""
    monkeypatch.setattr(services, "db", dbmod.Database(tmp_path / "printready.db"))
    monkeypatch.setattr(services, "store", storemod.Store(tmp_path))
    limiter.reset()
    return tmp_path


@pytest.fixture
def anon(fresh):
    return TestClient(app)


def signed_in(client: TestClient) -> TestClient:
    r = client.post("/api/workspace")
    assert r.status_code == 200, r.text
    return TestClient(app, headers={"Authorization": f"Bearer {r.json()['token']}"})


@pytest.fixture
def client(anon):
    return signed_in(anon)


def upload(client, name="01_calibration_cube.stl", mesh=None):
    data = stl_bytes(mesh if mesh is not None else SAMPLES[name][0]())
    return client.post("/api/jobs", files={"file": (name, data, "application/octet-stream")})


def job_of(client, name="01_calibration_cube.stl", mesh=None):
    r = upload(client, name, mesh)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------- Requirement 1 ---

def test_workspace_token_is_long_and_stored_hashed(anon, fresh):
    token = anon.post("/api/workspace").json()["token"]
    assert len(token) >= 22  # 128 bits in url-safe base64
    raw = (fresh / "printready.db").read_bytes()
    assert token.encode() not in raw


@pytest.mark.parametrize("method, path", [("get", "/api/jobs"), ("get", "/api/workspace"),
                                          ("post", "/api/jobs/abc/slice"), ("get", "/api/jobs/abc/gcode")])
def test_token_required(anon, method, path):
    r = getattr(anon, method)(path)
    assert r.status_code == 401 and r.json()["detail"]


def test_bad_token_is_refused(anon):
    r = anon.get("/api/jobs", headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code == 401
    r = anon.get("/api/jobs", headers={"Authorization": "Basic abc"})
    assert r.status_code == 401


def test_other_workspaces_parts_are_invisible(anon):
    a, b = signed_in(anon), signed_in(anon)
    job = job_of(a)
    for r in (b.get(f"/api/jobs/{job['job_id']}"), b.delete(f"/api/jobs/{job['job_id']}"),
              b.post(f"/api/jobs/{job['job_id']}/slice"), b.get(f"/api/jobs/{job['job_id']}/mesh")):
        assert r.status_code == 404
    assert r.json()["detail"] == b.get("/api/jobs/doesnotexist").json()["detail"]
    assert b.get("/api/jobs").json() == []


def test_token_in_query_works_for_downloads_only(client):
    token = client.headers["Authorization"].split()[1]
    plain = TestClient(app)
    assert plain.get(f"/api/jobs?token={token}").status_code == 200
    assert plain.post(f"/api/jobs/x/slice?token={token}").status_code == 401


def test_idle_workspaces_are_removed(anon, fresh):
    a = signed_in(anon)
    job = job_of(a)
    ws_id = a.get("/api/workspace").json()["workspace_id"]
    services.db.touch(ws_id, time.time() - 31 * 86400)
    assert services.remove_idle_workspaces() == 1
    assert a.get("/api/jobs").status_code == 401
    assert not (fresh / "jobs" / job["job_id"]).exists()


def test_workspace_creation_is_rate_limited(anon, monkeypatch):
    monkeypatch.setattr(services, "WORKSPACES_PER_ADDRESS_HOUR", 2)
    assert anon.post("/api/workspace").status_code == 200
    assert anon.post("/api/workspace").status_code == 200
    r = anon.post("/api/workspace")
    assert r.status_code == 429 and "minutes" in r.json()["detail"]


# ------------------------------------------------------- Requirement 2 ---

def test_upload_returns_a_checked_job(client):
    job = job_of(client, "02_overhang_wedge.stl")
    assert job["version"] >= 1 and job["name"] == "02 overhang wedge"
    assert job["settings"]["printer_id"] == "generic_220"
    assert any(r["type"] == "overhang" for r in job["results"]["risks"]["risks"])
    assert job["results"]["risks"]["settings_hash"] == job["settings_hash"] and job["stale"] == []
    assert job["readiness"]["risks_checked"] and not job["readiness"]["ready"]


def test_bad_upload_gets_a_plain_message(client):
    r = client.post("/api/jobs", files={"file": ("part.dwg", b"x" * 100, "application/octet-stream")})
    assert r.status_code == 400 and "STL, 3MF, OBJ or STEP" in r.json()["detail"]
    r = client.post("/api/jobs", files={"file": ("part.stl", b"not a mesh" * 20, "application/octet-stream")})
    assert r.status_code == 400 and "STL" in r.json()["detail"]


def test_too_large_upload(client, monkeypatch):
    monkeypatch.setattr(services, "SETTINGS", dataclasses.replace(services.SETTINGS, max_upload_bytes=500))
    r = upload(client)
    assert r.status_code == 413


def test_job_quota(client, monkeypatch):
    monkeypatch.setattr(services, "JOBS_PER_WORKSPACE", 2)
    job_of(client)
    job_of(client)
    r = upload(client)
    assert r.status_code == 409 and "Delete one" in r.json()["detail"]


def test_upload_rate_limit(client, monkeypatch):
    monkeypatch.setattr(services, "UPLOADS_PER_WORKSPACE_HOUR", 1)
    job_of(client)
    assert upload(client).status_code == 429


# ------------------------------------------------------- Requirement 3 ---

def test_list_get_delete(client, fresh):
    a = job_of(client, "01_calibration_cube.stl")
    time.sleep(0.01)
    b = job_of(client, "10_ball.stl")
    listed = client.get("/api/jobs").json()
    assert [x["job_id"] for x in listed] == [b["job_id"], a["job_id"]]
    assert listed[0]["worst"] == "critical" and listed[1]["worst"] == "ok"
    assert client.get(f"/api/jobs/{a['job_id']}").json()["job_id"] == a["job_id"]
    assert client.delete(f"/api/jobs/{a['job_id']}").status_code == 204
    assert client.get(f"/api/jobs/{a['job_id']}").status_code == 404
    assert not (fresh / "jobs" / a["job_id"]).exists()
    assert [x["job_id"] for x in client.get("/api/jobs").json()] == [b["job_id"]]


def test_viewer_mesh_round_trips(client):
    job = job_of(client, "02_overhang_wedge.stl")
    data = client.get(f"/api/jobs/{job['job_id']}/mesh").content
    v, f = read_view_bytes(data)
    assert len(f) == job["stats"]["triangles"]
    assert np.allclose(np.ptp(v, axis=0), job["stats"]["size"], atol=1e-3)
    risk = next(r for r in job["results"]["risks"]["risks"] if r["type"] == "overhang")
    assert risk["display_face_indices"] is None  # small mesh: the viewer shows the stored mesh


def test_big_mesh_gets_a_simplified_view_with_mapped_risk_faces(client):
    ball = trimesh.creation.icosphere(subdivisions=7, radius=20)   # 327,680 triangles
    job = job_of(client, "ball.stl", ball)
    assert job["view_simplified"]
    v, f = read_view_bytes(client.get(f"/api/jobs/{job['job_id']}/mesh").content)
    assert len(f) <= 300_000
    risk = next(r for r in job["results"]["risks"]["risks"] if r["type"] == "bed_adhesion")
    shown = risk["display_face_indices"]
    assert shown, "the bottom of the ball should be highlighted on the simplified mesh"
    centres = v[f[shown]].mean(axis=1)
    assert centres[:, 2].mean() < v[:, 2].min() + 3  # the highlighted faces are at the bottom


# ------------------------------------------------------- Requirement 4 ---

def test_settings_change_and_stale_results(client):
    job = job_of(client)
    old_hash = job["settings_hash"]
    r = client.patch(f"/api/jobs/{job['job_id']}/settings",
                     json={"version": job["version"], "changes": {"infill_percent": 30}})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["settings_hash"] != old_hash and new["version"] == job["version"] + 1
    assert new["results"]["risks"] is not None and "risks" in new["stale"]
    assert new["settings_reviewed"] and not new["readiness"]["risks_checked"]


def test_old_version_is_refused(client):
    job = job_of(client)
    url = f"/api/jobs/{job['job_id']}/settings"
    assert client.patch(url, json={"version": job["version"], "changes": {"walls": 3}}).status_code == 200
    r = client.patch(url, json={"version": job["version"], "changes": {"walls": 4}})
    assert r.status_code == 409 and "Reload" in r.json()["detail"]
    assert client.get(f"/api/jobs/{job['job_id']}").json()["settings"]["walls"] == 3


@pytest.mark.parametrize("changes, words", [({"layer_mm": 0.9}, "layer"), ({"colour": "red"}, "Unknown"),
                                            ({"printer_id": "nope"}, "nope"), ({"infill_percent": 200}, "infill")])
def test_bad_settings_are_explained(client, changes, words):
    job = job_of(client)
    r = client.patch(f"/api/jobs/{job['job_id']}/settings", json={"version": job["version"], "changes": changes})
    assert r.status_code in (400, 422) and words.lower() in r.json()["detail"].lower()


def test_changing_printer_fixes_an_unsupported_nozzle(client):
    job = job_of(client)
    r = client.patch(f"/api/jobs/{job['job_id']}/settings",
                     json={"version": job["version"], "changes": {"printer_id": "prusa_mk4s"}})
    assert r.json()["settings"]["nozzle_mm"] == 0.4


def test_context_is_saved(client):
    job = job_of(client)
    r = client.patch(f"/api/jobs/{job['job_id']}/context",
                     json={"version": job["version"], "context": {"use": "load_bearing", "priorities": ["strength"]}})
    assert r.status_code == 200 and r.json()["context"]["use"] == "load_bearing"
    r = client.patch(f"/api/jobs/{job['job_id']}/context",
                     json={"version": r.json()["version"], "context": {"use": "weaponry"}})
    assert r.status_code == 400


def test_scale_from_inches(client):
    job = job_of(client, "08_designed_in_inches.stl")
    assert any(r["type"] == "units" for r in job["results"]["risks"]["risks"])
    r = client.post(f"/api/jobs/{job['job_id']}/scale", json={"version": job["version"], "factor": 25.4})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["stats"]["size"][0] == pytest.approx(50.8, abs=0.01)
    assert new["units"]["unit"] == "mm" and new["model_key"] != job["model_key"]
    assert not any(x["type"] == "units" for x in new["results"]["risks"]["risks"])


def test_rename(client):
    job = job_of(client)
    r = client.patch(f"/api/jobs/{job['job_id']}", json={"version": job["version"], "name": "  Phone   stand "})
    assert r.json()["name"] == "Phone stand"
    assert client.get("/api/jobs").json()[0]["name"] == "Phone stand"


# ------------------------------------------------------- Requirement 5 ---

def test_orientations_and_applying_one(client):
    job = job_of(client, "04_tall_pin.stl")
    cands = client.get(f"/api/jobs/{job['job_id']}/orientations").json()
    assert cands and any(c["current"] for c in cands)
    best = cands[0]
    assert best["height_mm"] == pytest.approx(6, abs=0.01)
    job = client.get(f"/api/jobs/{job['job_id']}").json()
    r = client.patch(f"/api/jobs/{job['job_id']}/settings",
                     json={"version": job["version"], "changes": {"rotation": best["rotation"]}})
    job = r.json()
    assert not job["settings_reviewed"]  # a rotation alone is not a settings review
    job = client.post(f"/api/jobs/{job['job_id']}/analyze").json()
    assert not any(x["type"] == "tipping" for x in job["results"]["risks"]["risks"])
    again = client.get(f"/api/jobs/{job['job_id']}/orientations").json()
    assert next(c for c in again if c["current"])["height_mm"] == pytest.approx(6, abs=0.01)
    assert "orientations" not in client.get(f"/api/jobs/{job['job_id']}").json()["stale"]


def test_recommend_applies_settings_with_reasons(client):
    job = job_of(client, "02_overhang_wedge.stl")
    job = client.patch(f"/api/jobs/{job['job_id']}/context",
                       json={"version": job["version"], "context": {"use": "load_bearing"}}).json()
    job = client.post(f"/api/jobs/{job['job_id']}/recommend").json()
    assert job["settings"]["supports"] == "bed_only" and job["settings"]["infill_percent"] == 40
    assert job["settings_reviewed"] and job["stale"] == []
    reasons = job["results"]["recommendation"]["reasons"]
    assert {r["setting"] for r in reasons} >= {"material_id", "layer_mm", "supports"}


def test_recommend_keeps_a_material_the_user_chose(client):
    job = job_of(client)
    job = client.patch(f"/api/jobs/{job['job_id']}/settings",
                       json={"version": job["version"], "changes": {"material_id": "petg"}}).json()
    job = client.post(f"/api/jobs/{job['job_id']}/recommend").json()
    assert job["settings"]["material_id"] == "petg" and job["material_chosen"]


def test_slice_estimate_toolpath_and_gcode(client):
    job = job_of(client)
    job = client.patch(f"/api/jobs/{job['job_id']}/settings",
                       json={"version": job["version"], "changes": {"printer_id": "bambu_x1c"}}).json()
    job = client.post(f"/api/jobs/{job['job_id']}/slice").json()
    est = job["results"]["estimate"]
    assert est["source"] == "slicer" and est["settings_hash"] == job["settings_hash"]
    assert job["readiness"]["estimate_fresh"] and job["readiness"]["ready"] is False  # risks were for old printer
    job = client.post(f"/api/jobs/{job['job_id']}/analyze").json()
    assert job["readiness"]["ready"]
    tp = Toolpath.from_bytes(client.get(f"/api/jobs/{job['job_id']}/toolpath").content)
    assert tp.settings_hash == job["settings_hash"] and len(tp.layer_z) == 100
    r = client.get(f"/api/jobs/{job['job_id']}/gcode")
    assert r.status_code == 200 and b"G1" in r.content
    assert 'filename="01_calibration_cube.gcode"' in r.headers["content-disposition"]


def test_downloads_before_slicing_are_404(client):
    job = job_of(client)
    assert client.get(f"/api/jobs/{job['job_id']}/toolpath").status_code == 404
    assert "slice the part first" in client.get(f"/api/jobs/{job['job_id']}/gcode").json()["detail"]


def test_slow_step_keeps_a_change_made_meanwhile(client, monkeypatch):
    job = job_of(client)
    real = services.slice_plate

    def slow_slice(*args, **kwargs):
        # While "slicing", the user changes the infill in another tab.
        current = client.get(f"/api/jobs/{job['job_id']}").json()
        client.patch(f"/api/jobs/{job['job_id']}/settings",
                     json={"version": current["version"], "changes": {"infill_percent": 50}})
        return real(*args, **kwargs)

    monkeypatch.setattr(services, "slice_plate", slow_slice)
    after = client.post(f"/api/jobs/{job['job_id']}/slice").json()
    assert after["settings"]["infill_percent"] == 50       # the change was kept
    assert after["results"]["estimate"] is not None
    assert "estimate" in after["stale"]                     # and the estimate shows it was for older settings


def test_second_slice_while_one_runs_is_refused(client):
    job = job_of(client)
    services.store.start(job["job_id"], "sliced")
    try:
        r = client.post(f"/api/jobs/{job['job_id']}/slice")
        assert r.status_code == 409 and "already" in r.json()["detail"]
    finally:
        services.store.finish(job["job_id"])


def test_slice_rate_limit(client, monkeypatch):
    monkeypatch.setattr(services, "SLICES_PER_WORKSPACE_HOUR", 1)
    job = job_of(client)
    assert client.post(f"/api/jobs/{job['job_id']}/slice").status_code == 200
    assert client.post(f"/api/jobs/{job['job_id']}/slice").status_code == 429


# ------------------------------------------------------- Requirement 7 ---

def test_profiles_without_and_with_a_token(anon, client):
    public = anon.get("/api/profiles").json()
    assert len(public["printers"]) == 13 and public["currency"] == "USD"
    r = client.post("/api/profiles/printers", json={"name": "My Voron", "build_mm": [350, 350, 340]})
    assert r.status_code == 200 and r.json()["custom"] and "max_bed_c" in r.json()["filled_in"]
    mine = client.get("/api/profiles").json()
    assert any(p["id"] == "custom_my_voron" for p in mine["printers"])
    assert not any(p["id"] == "custom_my_voron" for p in anon.get("/api/profiles").json()["printers"])
    assert client.post("/api/profiles/materials", json={"filament_type": "PLA"}).status_code == 400


def test_custom_printer_can_be_used_for_a_job(client):
    client.post("/api/profiles/printers", json={"name": "Big one", "build_mm": [400, 400, 400]})
    job = job_of(client, "09_too_big.stl")
    job = client.patch(f"/api/jobs/{job['job_id']}/settings",
                       json={"version": job["version"], "changes": {"printer_id": "custom_big_one"}}).json()
    job = client.post(f"/api/jobs/{job['job_id']}/analyze").json()
    assert not any(r["type"] == "build_volume" for r in job["results"]["risks"]["risks"])


def test_prices_and_currency(client):
    r = client.patch("/api/workspace", json={"currency": "SGD", "prices": {"pla": 30}})
    assert r.json()["currency"] == "SGD"
    pla = next(m for m in client.get("/api/profiles").json()["materials"] if m["id"] == "pla")
    assert pla["price_per_kg"] == 30
    job = job_of(client)
    job = client.post(f"/api/jobs/{job['job_id']}/slice").json()
    assert job["results"]["estimate"]["currency"] == "SGD"
    # a price change makes the estimate stale
    client.patch("/api/workspace", json={"prices": {"pla": 31}})
    assert "estimate" in client.get(f"/api/jobs/{job['job_id']}").json()["stale"]
    assert client.patch("/api/workspace", json={"prices": {"unobtainium": 5}}).status_code == 400


def test_samples_list_and_upload(anon, client):
    listed = anon.get("/api/samples").json()
    assert {"file": "02_overhang_wedge.stl", "label": "Overhang wedge"} in listed
    r = client.post("/api/jobs/sample", json={"file": "02_overhang_wedge.stl"})
    assert r.status_code == 200 and r.json()["name"] == "02 overhang wedge"
    for bad in ("../conftest.py", "make_samples.py", "99_missing.stl"):
        assert client.post("/api/jobs/sample", json={"file": bad}).status_code == 404


# ------------------------------------------------------- Requirement 8 ---

def test_every_error_has_one_shape(client):
    responses = [client.get("/api/jobs/nope"), client.post("/api/jobs/nope/scale", json={"factor": 2}),
                 client.post("/api/jobs", files={"file": ("a.xyz", b"1", "text/plain")})]
    for r in responses:
        assert r.status_code >= 400 and set(r.json()) == {"detail"} and isinstance(r.json()["detail"], str)
