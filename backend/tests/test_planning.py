"""Spec 03, Requirements 4-5: orientation search and settings recommendations."""
import numpy as np
import pytest
import trimesh

from app.geometry import measure, placed
from app.planning.orient import find_orientations, rotation_to_down
from app.planning.recommend import rank_materials, recommend
from app.planning.rules import RULES, SETTINGS, Facts, apply_rules
from app.planning.settings import print_setup
from app.profiles import material, materials, printer
from app.risks import PrintSetup, analyze
from app.schemas import Adhesion, PartContext, PrintSettings, SupportMode

from .conftest import SAMPLES

X1C = printer("bambu_x1c")
SETUP = print_setup(X1C, material("pla"), PrintSettings(printer_id="bambu_x1c"))


# ------------------------------------------------------- Requirement 4 ---

@pytest.mark.parametrize("d", [(0, 0, -1), (0, 0, 1), (1, 0, 0), (0.3, -0.5, 0.8)])
def test_rotation_to_down_points_direction_at_the_bed(d):
    r = rotation_to_down(np.asarray(d))
    unit = np.asarray(d, float) / np.linalg.norm(d)
    assert np.allclose(r @ unit, [0, 0, -1], atol=1e-9)
    assert np.allclose(r @ r.T, np.eye(3), atol=1e-9) and np.isclose(np.linalg.det(r), 1)


def test_tall_pin_is_laid_down():
    best = find_orientations(SAMPLES["04_tall_pin.stl"][0](), SETUP)[0]
    assert best.height_mm == pytest.approx(6, abs=0.01)
    assert best.fits and "tall" in best.reason


def test_wedge_is_turned_so_its_overhangs_need_no_support():
    wedge = SAMPLES["02_overhang_wedge.stl"][0]()
    upright = find_orientations(wedge, SETUP, limit=30)
    best = upright[0]
    assert best.support_area_mm2 < 1 and best.reason.startswith("Needs no support")
    as_modelled = next(c for c in upright if np.allclose(c.down, (0, 0, -1), atol=1e-6))
    assert as_modelled.support_area_mm2 > 300


def test_part_that_only_fits_turned_gets_a_quarter_turn():
    bar = trimesh.creation.box(extents=(50, 300, 10))   # too long in y, fits in x on a 320 x 250 bed
    setup = PrintSetup(bed_mm=(320, 250, 300))
    best = find_orientations(bar, setup)[0]
    assert best.fits
    p = placed(bar, best.rotation)
    assert p.extents[0] <= 320 and p.extents[1] <= 250


def test_candidates_that_do_not_fit_come_last():
    huge = trimesh.creation.box(extents=(400, 400, 10))
    cands = find_orientations(huge, SETUP, limit=10)
    assert not any(c.fits for c in cands)
    assert all("Does not fit" in c.reason for c in cands)


def test_current_orientation_is_marked():
    cands = find_orientations(SAMPLES["04_tall_pin.stl"][0](), SETUP, current=np.eye(3), limit=10)
    marked = [c for c in cands if c.current]
    assert len(marked) == 1 and np.allclose(marked[0].down, (0, 0, -1))


def test_candidates_carry_rechecked_risk_counts():
    cands = find_orientations(SAMPLES["10_ball.stl"][0](), SETUP)
    assert all(c.critical >= 1 for c in cands)  # a ball touches the bed at a point whichever way up


# ------------------------------------------------------- Requirement 5 ---

def _facts(**kw):
    return Facts(printer=X1C, material=material("pla"), **kw)


def test_every_setting_gets_a_value_and_a_reason():
    fired = apply_rules(_facts())
    assert [r.setting for r, _ in fired] == list(SETTINGS)
    for rule, value in fired:
        text = rule.reason.format(f=_facts(), v=value)
        assert text and "{" not in text


FACT_CASES = [
    _facts(), _facts(use="load_bearing"), _facts(use="decorative"), _facts(use="everyday"),
    _facts(priorities={"looks"}), _facts(priorities={"speed"}), _facts(priorities={"strength"}),
    _facts(priorities={"save_material"}), _facts(environment="outdoors"), _facts(support_areas=2),
    _facts(no_contact=True), _facts(small_contact=True), _facts(slender=True), _facts(warping=True),
    Facts(printer=X1C, material=material("abs")),
    Facts(printer=printer("prusa_mk4s"), material=material("pla"), thinnest_mm=0.3, thin_critical=True),
]


def test_every_rule_fires_in_some_case():
    fired = {rule.id for f in FACT_CASES for rule, _ in apply_rules(f)}
    assert fired == {r.id for r in RULES}


def test_smaller_nozzle_for_walls_too_thin_to_print():
    f = Facts(printer=printer("prusa_mk4s"), material=material("pla"), thinnest_mm=0.3, thin_critical=True)
    values = {rule.setting: v for rule, v in apply_rules(f)}
    assert values["nozzle_mm"] == 0.25
    assert 0.25 * 0.25 <= values["layer_mm"] <= 0.75 * 0.25


def _report(name, setup=SETUP):
    mesh = SAMPLES[name][0]()
    return analyze(mesh, None, setup), measure(mesh)


def test_recommending_again_with_supports_on_keeps_them_on():
    """Overhangs held by supports are notes, but they still need the supports: no flip-flopping."""
    supported = print_setup(X1C, material("pla"), PrintSettings(printer_id="bambu_x1c", supports="bed_only"))
    report, stats = _report("02_overhang_wedge.stl", supported)
    assert all(r.severity.value == "info" for r in report.risks if r.type.value == "overhang")
    rec = recommend(report, stats, PartContext(), X1C, materials(),
                    PrintSettings(printer_id="bambu_x1c", supports="bed_only"), False)
    assert rec.settings.supports == SupportMode.bed_only


def test_recommendation_follows_the_risks():
    report, stats = _report("02_overhang_wedge.stl")
    rec = recommend(report, stats, PartContext(), X1C, materials(), PrintSettings(printer_id="bambu_x1c"), False)
    assert rec.settings.supports == SupportMode.bed_only
    report, stats = _report("10_ball.stl")
    rec = recommend(report, stats, PartContext(), X1C, materials(), PrintSettings(printer_id="bambu_x1c"), False)
    assert rec.settings.adhesion == Adhesion.raft


def test_recommendation_has_a_reason_for_every_setting():
    report, stats = _report("01_calibration_cube.stl")
    rec = recommend(report, stats, PartContext(use="load_bearing"), X1C, materials(),
                    PrintSettings(printer_id="bambu_x1c"), False)
    named = {r.setting for r in rec.reasons}
    assert named == set(SETTINGS) | {"material_id"}
    assert all(len(r.reason) > 20 for r in rec.reasons)
    assert rec.settings.infill_percent == 40 and rec.settings.walls == 4


def test_chosen_material_is_kept_and_a_poor_fit_is_flagged():
    report, stats = _report("01_calibration_cube.stl")
    current = PrintSettings(printer_id="bambu_a1", material_id="pla")
    rec = recommend(report, stats, PartContext(environment="hot", use="load_bearing"), printer("bambu_a1"),
                    materials(), current, material_chosen=True)
    assert rec.settings.material_id == "pla"
    assert any("poor fit" in w for w in rec.warnings)


def test_rotation_is_kept():
    report, stats = _report("01_calibration_cube.stl")
    turned = ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0))
    rec = recommend(report, stats, PartContext(), X1C, materials(),
                    PrintSettings(printer_id="bambu_x1c", rotation=turned), False)
    assert rec.settings.rotation == turned


def test_materials_are_ranked_for_the_use():
    hot = {f.material_id: f for f in rank_materials(PartContext(environment="hot", use="load_bearing"), X1C,
                                                       materials())}
    assert hot["pla"].verdict != "good" and "softens" in hot["pla"].reason
    flexible = rank_materials(PartContext(flexible=True), X1C, materials())
    assert flexible[0].material_id == "tpu_95a"
    beginner = rank_materials(PartContext(), printer("bambu_a1"), materials())
    assert beginner[0].material_id in {"pla", "pla_plus"}
    a1 = {f.material_id: f for f in beginner}
    assert a1["abs"].verdict != "good" and a1["pla_cf"].verdict != "good"


def test_ranking_is_sorted_and_scored():
    ranking = rank_materials(PartContext(environment="outdoors"), X1C, materials())
    scores = [f.score for f in ranking]
    assert scores == sorted(scores, reverse=True)
    assert all(0 <= s <= 100 for s in scores)
