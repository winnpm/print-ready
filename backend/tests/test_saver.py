"""Spec 08 B: the material saver."""
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.planning.saver import proposals
from app.schemas import PartContext, PrintSettings

from .test_api import anon, client, fresh, job_of  # noqa: F401  (fixtures)


def find(client, job):
    r = client.post(f"/api/jobs/{job['job_id']}/saver")
    assert r.status_code == 200, r.text
    return r.json()


def heavy(client, job, **extra):
    changes = {"printer_id": "bambu_x1c", "infill_percent": 30, "walls": 4, "top_layers": 6, "adhesion": "brim",
               **extra}
    r = client.patch(f"/api/jobs/{job['job_id']}/settings", json={"version": job["version"], "changes": changes})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------- Requirements B1, B4 ---

def test_finds_real_savings_with_a_reason_each(client):
    job = heavy(client, job_of(client))
    out = find(client, job)
    sv = out["results"]["saver"]
    settings = {c["setting"]: c["value"] for c in sv["changes"]}
    assert settings == {"infill_percent": 8, "infill_pattern": "lightning", "walls": 2, "top_layers": 4,
                        "adhesion": "skirt"}
    assert all(len(c["reason"]) > 15 for c in sv["changes"])
    assert sv["current"]["source"] == "slicer" and sv["proposed"]["source"] == "slicer"
    assert sv["saved_g"] == pytest.approx(sv["current"]["filament_g"] - sv["proposed"]["filament_g"], abs=0.01)
    assert sv["saved_share"] > 0.2 and sv["saved_s"] > 0 and not sv["lean"]
    assert out["settings"]["walls"] == 4  # finding savings changes nothing


def test_result_is_cached_until_settings_change(client):
    job = heavy(client, job_of(client))
    first = find(client, job)
    again = find(client, first)
    assert again["results"]["saver"] == first["results"]["saver"]
    r = client.patch(f"/api/jobs/{job['job_id']}/settings", json={"version": again["version"], "changes": {"walls": 5}})
    assert "saver" in r.json()["stale"]


# ------------------------------------------------------- Requirement B2 ---

def test_load_bearing_and_outdoor_limits():
    load = proposals(PrintSettings(infill_percent=40, walls=5, infill_pattern="gyroid"),
                     PartContext(use="load_bearing"), None)
    by = {p.setting: p.value for p in load}
    assert by["infill_percent"] == 15 and by["walls"] == 3 and "infill_pattern" not in by
    out = {p.setting: p.value for p in proposals(PrintSettings(walls=4), PartContext(environment="outdoors"), None)}
    assert out["walls"] == 3


settings_st = st.builds(PrintSettings, infill_percent=st.integers(0, 100), walls=st.integers(1, 10),
                        top_layers=st.integers(0, 20), bottom_layers=st.integers(0, 20),
                        adhesion=st.sampled_from(["none", "skirt", "brim", "raft"]),
                        supports=st.sampled_from(["off", "bed_only", "everywhere"]))
context_st = st.builds(PartContext, use=st.sampled_from([None, "decorative", "everyday", "load_bearing"]),
                       environment=st.sampled_from([None, "indoors", "outdoors", "hot"]))


@settings(max_examples=200, deadline=None)
@given(settings_st, context_st)
def test_proposals_only_ever_lighten_and_respect_the_limits(s, ctx):
    for p in proposals(s, ctx, None):
        if p.setting == "infill_percent":
            assert p.value < s.infill_percent
            assert p.value >= (15 if ctx.use == "load_bearing" else 0)
        if p.setting == "walls":
            assert p.value < s.walls and p.value >= 2
            if ctx.use == "load_bearing" or ctx.environment == "outdoors":
                assert p.value >= 3
        if p.setting == "top_layers":
            assert 3 <= p.value < s.top_layers
        if p.setting == "infill_pattern":
            assert ctx.use != "load_bearing"
        PrintSettings.model_validate({**s.model_dump(), p.setting: p.value})  # always a valid setting


# ------------------------------------------------------- Requirement B3 ---

def test_brim_is_not_removed_when_the_check_calls_for_it(client):
    """The tall pin wobbles, so the saver never proposes dropping its brim. (The risk re-check that drops changes is
    tested by test_supports_everywhere_kept_when_bed_supports_cannot_reach.)"""
    job = heavy(client, job_of(client, "04_tall_pin.stl"))
    sv = find(client, job)["results"]["saver"]
    assert "adhesion" not in {c["setting"] for c in sv["changes"]}


def test_supports_everywhere_kept_when_bed_supports_cannot_reach(client):
    from app import services
    from .test_risks import _wedge_on_slab
    from .conftest import stl_bytes
    ws = services.workspace_for_token(client.headers["Authorization"].split()[1])
    j = services.upload(ws, "wedge_on_slab.stl", stl_bytes(_wedge_on_slab()))
    j = services.update_settings(ws, j.job_id, {"supports": "everywhere", "printer_id": "bambu_x1c"}, j.version)
    sv = services.material_saver(ws, j.job_id).results.saver
    assert "supports" not in {c.setting for c in sv.changes}
    assert any("Supports everywhere" in d for d in sv.dropped)


# ------------------------------------------------------- Requirements B5, B6 ---

def test_lean_settings_say_so(client):
    job = job_of(client)
    job = client.patch(f"/api/jobs/{job['job_id']}/settings", json={"version": job["version"], "changes": {
        "infill_percent": 8, "infill_pattern": "lightning", "printer_id": "bambu_x1c"}}).json()
    sv = find(client, job)["results"]["saver"]
    assert sv["lean"] and sv["changes"] == [] and sv["proposed"] is None
    r = client.post(f"/api/jobs/{job['job_id']}/saver/apply", json={"version": client.get(f"/api/jobs/{job['job_id']}").json()["version"]})
    assert r.status_code == 400 and "already lean" in r.json()["detail"]


def test_apply_uses_the_proposal_slice_and_is_undoable(client):
    job = find(client, heavy(client, job_of(client)))
    sv = job["results"]["saver"]
    applied = client.post(f"/api/jobs/{job['job_id']}/saver/apply", json={"version": job["version"]}).json()
    assert applied["settings"]["walls"] == 2 and applied["settings"]["infill_percent"] == 8
    assert applied["undo_label"] == "the material saver"
    est = applied["results"]["estimate"]
    assert est["filament_g"] == sv["proposed"]["filament_g"] and "estimate" not in applied["stale"]
    assert client.get(f"/api/jobs/{job['job_id']}/toolpath").status_code == 200
    back = client.post(f"/api/jobs/{job['job_id']}/undo", json={"version": applied["version"]}).json()
    assert back["settings"]["walls"] == 4


def test_apply_refuses_out_of_date_savings(client):
    job = find(client, heavy(client, job_of(client)))
    job = client.patch(f"/api/jobs/{job['job_id']}/settings", json={"version": job["version"], "changes": {"walls": 6}}).json()
    r = client.post(f"/api/jobs/{job['job_id']}/saver/apply", json={"version": job["version"]})
    assert r.status_code == 400 and "Find the savings again" in r.json()["detail"]
