"""Spec 03, Requirements 1-3: profiles and settings."""
import pytest
from pydantic import ValidationError

from app.planning.settings import print_setup, settings_hash
from app.profiles import (BadProfile, UnknownProfile, compatibility_warnings, make_custom_material,
                          make_custom_printer, material, materials, printer, printers)
from app.schemas import PrintSettings

EXPECTED_PRINTERS = {"bambu_x1c", "bambu_p1s", "bambu_a1", "bambu_h2d", "prusa_mk4s", "prusa_core_one",
                     "prusa_mini", "creality_ender3_v3", "creality_k1", "creality_k1c", "elegoo_neptune4_pro",
                     "anycubic_kobra3", "generic_220"}
EXPECTED_MATERIALS = {"pla", "pla_plus", "pla_cf", "petg", "petg_cf", "abs", "asa", "tpu_95a", "nylon"}


# ------------------------------------------------------- Requirements 1-2 ---

def test_built_in_profiles_load_and_are_complete():
    assert {p.id for p in printers()} == EXPECTED_PRINTERS
    assert {m.id for m in materials()} == EXPECTED_MATERIALS
    assert not any(p.custom for p in printers()) and not any(m.custom for m in materials())


def test_unknown_profile():
    with pytest.raises(UnknownProfile, match="no_such"):
        printer("no_such")


def test_custom_printer_fills_and_reports_defaults():
    p = make_custom_printer({"name": "My Voron 2.4", "build_mm": [350, 350, 340], "enclosed": True})
    assert p.custom and p.id == "custom_my_voron_2_4"
    assert p.enclosed and p.build_mm == (350, 350, 340)
    assert "max_bed_c" in p.filled_in and "build_mm" not in p.filled_in and "enclosed" not in p.filled_in


@pytest.mark.parametrize("data, needs", [({"build_mm": [200, 200, 200]}, "name"), ({"name": "x"}, "build_mm")])
def test_custom_printer_needs_name_and_volume(data, needs):
    with pytest.raises(BadProfile, match=needs):
        make_custom_printer(data)


def test_custom_printer_bad_values_are_explained():
    with pytest.raises(BadProfile, match="build"):
        make_custom_printer({"name": "x", "build_mm": [0, 200, 200]})
    with pytest.raises(BadProfile, match="Unknown fields: colour"):
        make_custom_printer({"name": "x", "build_mm": [200, 200, 200], "colour": "red"})


def test_custom_material_takes_defaults_from_same_type():
    m = make_custom_material({"name": "Brand X PETG", "filament_type": "petg", "price_per_kg": 18})
    assert m.custom and m.filament_type == "PETG"
    assert m.nozzle_c == material("petg").nozzle_c and m.price_per_kg == 18
    assert "nozzle_c" in m.filled_in and "price_per_kg" not in m.filled_in


def test_custom_material_of_unknown_type_falls_back_to_pla():
    m = make_custom_material({"name": "Mystery", "filament_type": "PEEK"})
    assert m.filament_type == "PEEK" and m.nozzle_c == material("pla").nozzle_c


def test_compatibility_warnings():
    a1, x1c = printer("bambu_a1"), printer("bambu_x1c")
    assert any("enclosure" in w for w in compatibility_warnings(a1, material("abs")))
    assert any("hardened" in w for w in compatibility_warnings(a1, material("pla_cf")))
    assert not compatibility_warnings(x1c, material("pla_cf"))
    cold = make_custom_printer({"name": "Cold bed", "build_mm": [200, 200, 200], "max_bed_c": 60})
    assert any("°C bed" in w for w in compatibility_warnings(cold, material("abs")))
    assert not any("°C bed" in w for w in compatibility_warnings(printer("prusa_mini"), material("abs")))
    assert any("nozzles" in w for w in compatibility_warnings(x1c, material("pla"), nozzle_mm=1.0))


# ------------------------------------------------------- Requirement 3 ---

@pytest.mark.parametrize("bad", [
    {"layer_mm": 0.05},                      # under 25% of a 0.4 mm nozzle
    {"layer_mm": 0.32},                      # over 75%
    {"infill_percent": 101},
    {"walls": 0},
    {"top_layers": 21},
    {"infill_pattern": "spirograph"},
    {"supports": "sometimes"},
    {"adhesion": "glue"},
])
def test_settings_are_validated(bad):
    with pytest.raises(ValidationError):
        PrintSettings(**bad)


def test_layer_range_follows_nozzle():
    PrintSettings(nozzle_mm=0.6, layer_mm=0.4)
    with pytest.raises(ValidationError):
        PrintSettings(nozzle_mm=0.2, layer_mm=0.2)


def test_settings_hash_changes_with_settings_and_model():
    base = PrintSettings()
    h = settings_hash(base, "model-a")
    assert h == settings_hash(PrintSettings(), "model-a")
    assert h != settings_hash(base.model_copy(update={"infill_percent": 16}), "model-a")
    assert h != settings_hash(base, "model-b")
    assert len(h) == 16


def test_print_setup_uses_profiles():
    s = PrintSettings(printer_id="prusa_mk4s", material_id="petg", nozzle_mm=0.6, layer_mm=0.3)
    setup = print_setup(printer("prusa_mk4s"), material("petg"), s)
    assert setup.bed_mm == (250, 210, 220)
    assert setup.overhang_limit_deg == material("petg").overhang_limit_deg
    assert setup.bridge_limit_mm == material("petg").bridge_limit_mm
    assert setup.nozzle_mm == 0.6 and setup.layer_mm == 0.3
    assert print_setup(printer("prusa_mk4s"), material("petg"),
                       s.model_copy(update={"support_angle_deg": 30})).overhang_limit_deg == 30
