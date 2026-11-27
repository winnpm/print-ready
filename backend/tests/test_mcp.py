"""Spec 07: the MCP server. Direct calls for the details, one real stdio round trip for the protocol."""
import asyncio
import json
import os
import sys

import pytest

from app import mcp_server as m
from app import services

from .conftest import SAMPLES_DIR
from .test_api import fresh  # noqa: F401  (fixture)


@pytest.fixture
def roots(tmp_path, monkeypatch, fresh):
    project = tmp_path / "project"
    project.mkdir()
    (project / "bracket.stl").write_bytes((SAMPLES_DIR / "02_overhang_wedge.stl").read_bytes())
    (project / "notes.txt").write_text("not a model")
    outside = tmp_path / "outside.stl"
    outside.write_bytes((SAMPLES_DIR / "01_calibration_cube.stl").read_bytes())
    (project / "sneaky.stl").symlink_to(outside)
    monkeypatch.setenv("MCP_MODEL_ROOTS", f"{SAMPLES_DIR}:{project}")
    return project


# ------------------------------------------------------- Requirement 1 ---

def test_check_a_model_with_an_overhang(roots):
    out = m.check_model(str(roots / "bracket.stl"))
    assert out["size_mm"] == [40.0, 10.0, 15.0] and out["units_guess"]["unit"] == "mm"
    assert out["settings"]["supports"] == "bed_only"
    assert any(r["type"] == "overhang" and "held up by supports" in r["title"] for r in out["risks"])
    assert {r["setting"] for r in out["reasons"]} >= {"supports", "layer_mm", "material_id"}
    assert out["estimate"]["source"] == "slicer" and "PrusaSlicer" in out["estimate"]["note"]
    assert out["status"]["ready_to_print"] is True


def test_relative_paths_are_looked_up_in_the_allowed_folders(roots):
    assert m.check_model("bracket.stl", estimate=False)["file"] == "bracket.stl"
    assert m.check_model("04_tall_pin.stl", estimate=False)["file"] == "04_tall_pin.stl"


def test_purpose_picks_material_and_settings(roots):
    out = m.check_model("bracket.stl", purpose="Outdoor shelf bracket on my balcony, holds 2 kg", estimate=False)
    assert out["purpose_read_as"]["environment"] == "outdoors" and out["purpose_read_as"]["use"] == "load_bearing"
    assert out["settings"]["material_id"] != "pla" and out["settings"]["infill_percent"] == 40


@pytest.mark.parametrize("text, key, value", [
    ("goes on the car dashboard", "environment", "hot"), ("a phone case, needs to bend", "flexible", True),
    ("a desk organiser", "use", "everyday"), ("quick decorative figurine", "use", "decorative"),
])
def test_read_purpose(text, key, value):
    assert m.read_purpose(text)[key] == value


def test_chosen_printer_and_material_are_kept(roots):
    out = m.check_model("bracket.stl", printer="prusa_mk4s", material="petg", estimate=False)
    assert out["settings"]["printer_id"] == "prusa_mk4s" and out["settings"]["material_id"] == "petg"


def test_unknown_profile_lists_the_valid_ids(roots):
    with pytest.raises(ValueError, match="Valid ids: printers: bambu_x1c"):
        m.check_model("bracket.stl", printer="my_imaginary_printer")


def test_quick_check_skips_the_slicer(roots):
    assert m.check_model("bracket.stl", estimate=False)["estimate"] is None


def test_orient_turns_the_tall_pin(roots):
    out = m.check_model("04_tall_pin.stl", orient=True, estimate=False)
    assert out["turned_to_best_orientation"] and out["orientations"]
    assert out["size_mm"] == [6.0, 6.0, 60.0]  # the stored model keeps its frame
    assert not any(r["type"] == "tipping" for r in out["risks"])


def test_nothing_is_kept(roots):
    m.check_model("bracket.stl", estimate=False)
    assert services.list_jobs(m._workspace()) == []


# ------------------------------------------------------- Requirement 2 ---

def test_list_models_and_profiles(roots):
    models = m.list_models()
    assert str(roots / "bracket.stl") in models and not any(p.endswith(".txt") for p in models)
    profiles = m.list_profiles()
    assert {"id": "bambu_x1c", "name": "Bambu Lab X1 Carbon"} in profiles["printers"]
    assert any(x["id"] == "petg" for x in profiles["materials"])


# ------------------------------------------------------- Requirement 4 ---

@pytest.mark.parametrize("path, words", [
    ("/etc/passwd", "not a model file inside"),
    ("../outside.stl", "not a model file inside"),     # '..' out of the project
    ("sneaky.stl", "not a model file inside"),         # a symbolic link to a file outside
    ("notes.txt", "Only STL, 3MF, OBJ and STEP"),
    ("missing.stl", "not a model file inside"),
])
def test_refused_paths(roots, path, words):
    target = path if path.startswith("/") else str(roots / path)
    with pytest.raises(ValueError, match=words):
        m.check_model(target)


def test_refusal_names_the_allowed_folders(roots):
    with pytest.raises(ValueError, match=str(roots)):
        m.check_model("/etc/passwd")


# ------------------------------------------------------- Requirement 5 ---

def test_stdio_round_trip(tmp_path):
    """Start the real server process and talk MCP to it, as Kiro does."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def talk():
        env = {**os.environ, "MCP_MODEL_ROOTS": str(SAMPLES_DIR), "PYTHONPATH": os.getcwd()}
        env.pop("DATA_DIR", None)  # the server makes its own temporary folder
        params = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"], env=env)
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = sorted(t.name for t in (await s.list_tools()).tools)
                res = await s.call_tool("check_model", {"path": "10_ball.stl", "estimate": False})
                bad = await s.call_tool("check_model", {"path": "/etc/passwd"})
                return names, json.loads(res.content[0].text), bad

    names, out, bad = asyncio.run(talk())
    assert names == ["check_model", "list_models", "list_profiles"]
    assert any(r["type"] == "bed_adhesion" and r["severity"] == "critical" for r in out["risks"])
    assert bad.isError and "not a model file inside" in bad.content[0].text
