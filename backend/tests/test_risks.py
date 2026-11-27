"""Example tests for spec 02 (risk engine). Property tests are in test_risks_properties.py."""
import numpy as np
import pytest
import trimesh

from app.geometry import guess_units, load_model, measure, repair
from app.risks import PrintSetup, analyze
from app.risks.basic import check_build_volume
from app.schemas import RiskType, Severity

from .conftest import SAMPLES, SAMPLES_DIR, stl_bytes

ON_SIDE = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]  # turns +Z towards -Y: a standing part lies down


def run(mesh, rotation=None, setup=None):
    """The whole path a real upload takes: file bytes -> load -> repair -> measure -> check."""
    model = load_model("part.stl", stl_bytes(mesh))
    fixed, report = repair(model.mesh)
    units = guess_units(measure(fixed).size, model.units_known)
    return analyze(fixed, rotation, setup, units, report)


def found(report, type_, severity=None):
    return [r for r in report.risks if r.type == type_ and (severity is None or r.severity == severity)]


def box(size, at=(0, 0, 0)):
    b = trimesh.creation.box(extents=size)
    b.apply_translation(np.asarray(at, float) + np.asarray(size, float) / 2)
    return b


# ------------------------------------------------------------- samples ---

@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_each_sample_shows_its_risk(name):
    build, kind, severity = SAMPLES[name]
    report = run(build())
    if kind is None:
        assert not [r for r in report.risks if r.severity != Severity.info], report.summary
    else:
        assert found(report, RiskType(kind), Severity(severity)), report.summary
    assert not report.not_checked


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_sample_files_on_disk_match(name):
    path = SAMPLES_DIR / name
    if not path.exists():
        pytest.skip("samples folder not mounted")
    model = load_model(name, path.read_bytes())
    fixed, rep = repair(model.mesh)
    report = analyze(fixed, None, None, guess_units(measure(fixed).size, model.units_known), rep)
    _, kind, severity = SAMPLES[name]
    if kind is None:
        assert not [r for r in report.risks if r.severity != Severity.info], report.summary
    else:
        assert found(report, RiskType(kind), Severity(severity)), report.summary


# ------------------------------------------------------- Requirement 1 ---

def test_every_risk_is_complete():
    report = run(SAMPLES["02_overhang_wedge.stl"][0]())
    for r in report.risks:
        assert r.id and r.title and r.explanation and r.suggestion
    assert report.summary


def test_a_crashing_check_does_not_sink_the_scan():
    def check_boom(ctx):
        raise RuntimeError("bug")

    report = analyze(box((300, 10, 10)), checks=[check_boom, check_build_volume])
    assert found(report, RiskType.build_volume)
    assert report.not_checked == ["check_boom"]
    assert "Not checked" in report.summary


def test_time_budget_skips_later_checks_but_not_the_cheap_ones():
    report = analyze(box((300, 10, 10)), budget_s=-1)
    assert found(report, RiskType.build_volume)
    assert "overhangs" in report.not_checked and "wall thickness" in report.not_checked


def test_face_list_is_capped(monkeypatch):
    import app.risks.engine as engine
    monkeypatch.setattr(engine, "MAX_FACES_PER_RISK", 3)
    report = run(trimesh.creation.icosphere(subdivisions=2, radius=15))
    risk = found(report, RiskType.bed_adhesion)[0]
    assert len(risk.face_indices) <= 3
    if "total_faces" in risk.metrics:
        assert risk.metrics["total_faces"] > 3


def test_settings_hash_is_carried():
    assert analyze(box((10, 10, 10)), settings_hash="abc").settings_hash == "abc"


# ------------------------------------------------------- Requirements 2-4 ---

def test_build_volume_names_the_axis():
    risk = found(run(box((300, 40, 10))), RiskType.build_volume)[0]
    assert "x 300 mm" in risk.explanation and risk.severity == Severity.critical


def test_rotating_can_make_a_part_fit():
    tall = box((20, 20, 300))
    assert found(run(tall), RiskType.build_volume)
    assert not found(run(tall, setup=PrintSetup(bed_mm=(256, 400, 256)), rotation=ON_SIDE), RiskType.build_volume)


def test_millimetre_part_has_no_units_warning():
    assert not found(run(box((30, 20, 10))), RiskType.units)


def test_open_mesh_is_reported():
    # Subdivided so the open top has 32 edges: more than repair will fill.
    tray = box((30, 30, 10)).subdivide().subdivide().subdivide()
    top = tray.face_normals[:, 2] > 0.9
    open_tray = trimesh.Trimesh(vertices=tray.vertices, faces=tray.faces[~top])
    assert found(run(open_tray), RiskType.mesh_errors, Severity.warning)


# ------------------------------------------------------- Requirements 5-6 ---

def test_pieces_side_by_side_are_info():
    two = trimesh.util.concatenate([box((10, 10, 10)), box((10, 10, 10), at=(20, 0, 0))])
    risk = found(run(two), RiskType.separate_pieces)[0]
    assert risk.severity == Severity.info and risk.metrics["pieces"] == 2


def test_piece_resting_on_another_is_not_floating():
    stacked = trimesh.util.concatenate([box((20, 20, 10)), box((10, 10, 10), at=(5, 5, 10))])
    assert found(run(stacked), RiskType.separate_pieces, Severity.info)


def test_cavity_is_not_counted_as_a_piece():
    report = run(SAMPLES["06_sealed_cavity.stl"][0]())
    assert not found(report, RiskType.separate_pieces)
    assert found(report, RiskType.sealed_cavity)[0].metrics["cavity_volume_mm3"] == pytest.approx(3375, rel=1e-3)


# ------------------------------------------------------- Requirements 7-8 ---

def test_gentle_slope_is_not_an_overhang():
    # Sides lean out 26.6 degrees: within the 45 degree limit.
    pts = [(x, y, 0) for x in (0, 10) for y in (0, 10)] + [(x, y, 10) for x in (-5, 15) for y in (0, 10)]
    report = run(trimesh.convex.convex_hull(np.asarray(pts, float)))
    assert not found(report, RiskType.overhang)


def test_big_overhang_is_critical():
    pts = [(x, y, 0) for x in (0, 10) for y in (0, 40)] + [(x, y, 20) for x in (-25, 35) for y in (0, 40)]
    report = run(trimesh.convex.convex_hull(np.asarray(pts, float)))
    assert found(report, RiskType.overhang, Severity.critical)


def test_lower_overhang_limit_material_flags_more():
    pts = [(x, y, 0) for x in (0, 10) for y in (0, 10)] + [(x, y, 10) for x in (-5, 15) for y in (0, 10)]
    report = run(trimesh.convex.convex_hull(np.asarray(pts, float)), setup=PrintSetup(overhang_limit_deg=20))
    assert found(report, RiskType.overhang)


def test_long_bridge_sags():
    long = trimesh.boolean.union(
        [box((10, 10, 15)), box((10, 10, 15), at=(40, 0, 0)), box((50, 10, 3), at=(0, 0, 15))], engine="manifold")
    risk = found(run(long), RiskType.bridge)[0]
    assert risk.severity == Severity.warning
    assert risk.metrics["span_mm"] == pytest.approx(30, abs=0.5)


def test_short_bridge_span_is_the_gap():
    risk = found(run(SAMPLES["07_short_bridge.stl"][0]()), RiskType.bridge)[0]
    assert risk.metrics["span_mm"] == pytest.approx(8, abs=0.5)


def test_cantilever_is_not_a_short_bridge():
    # A T: 25 mm arms stick out from a 10 mm post. Each arm is 10 mm wide, but held at one end only.
    tee = trimesh.boolean.union([box((10, 10, 30), at=(25, 0, 0)), box((60, 10, 5), at=(0, 0, 30))],
                                engine="manifold")
    risks = found(run(tee), RiskType.bridge)
    assert risks and all(r.severity == Severity.warning for r in risks)


def _wedge_on_slab():
    """The overhang wedge standing on a wide slab: its overhangs have the slab straight below them."""
    wedge = SAMPLES["02_overhang_wedge.stl"][0]()
    wedge.apply_translation((0, 0, 2))
    return trimesh.boolean.union([wedge, box((60, 10, 2), at=(-20, 0, 0))], engine="manifold")


def test_supports_turn_overhangs_into_notes():
    wedge = SAMPLES["02_overhang_wedge.stl"][0]()
    for mode in ("bed_only", "everywhere"):
        risks = found(run(wedge, setup=PrintSetup(supports=mode)), RiskType.overhang)
        assert risks and all(r.severity == Severity.info and r.metrics["held_by_supports"] for r in risks)
        assert "held up by supports" in risks[0].title


def test_bed_supports_cannot_reach_an_overhang_above_the_model():
    part = _wedge_on_slab()
    blocked = found(run(part, setup=PrintSetup(supports="bed_only")), RiskType.overhang)
    assert blocked and all(r.severity == Severity.warning and "can't reach" in r.title for r in blocked)
    held = found(run(part, setup=PrintSetup(supports="everywhere")), RiskType.overhang)
    assert held and all(r.severity == Severity.info for r in held)


def test_supports_hold_a_long_bridge_but_a_short_one_stays_a_note():
    long = trimesh.boolean.union(
        [box((10, 10, 15)), box((10, 10, 15), at=(40, 0, 0)), box((50, 10, 3), at=(0, 0, 15))], engine="manifold")
    held = found(run(long, setup=PrintSetup(supports="bed_only")), RiskType.bridge)[0]
    assert held.severity == Severity.info and held.metrics["held_by_supports"]
    short = found(run(SAMPLES["07_short_bridge.stl"][0](), setup=PrintSetup(supports="bed_only")), RiskType.bridge)[0]
    assert short.title == "Short bridge" and "held_by_supports" not in short.metrics


def test_floating_ceiling_has_nothing_below():
    report = run(SAMPLES["11_floating_piece.stl"][0]())
    assert any("nothing below" in r.title for r in found(report, RiskType.bridge))


# ------------------------------------------------------- Requirement 9 ---

def test_wall_thinner_than_nozzle_is_critical():
    outer = box((30, 30, 20))
    inner = box((29.4, 29.4, 30), at=(0.3, 0.3, 2))
    cup = trimesh.boolean.difference([outer, inner], engine="manifold")
    risk = found(run(cup), RiskType.thin_wall, Severity.critical)[0]
    assert risk.metrics["thinnest_mm"] == pytest.approx(0.3, abs=0.02)


def test_thick_walls_are_fine():
    outer = box((30, 30, 20))
    inner = box((26, 26, 30), at=(2, 2, 2))
    cup = trimesh.boolean.difference([outer, inner], engine="manifold")
    assert not found(run(cup), RiskType.thin_wall)


def test_large_mesh_is_sampled():
    plate = box((60, 60, 0.6)).subdivide().subdivide().subdivide().subdivide().subdivide()
    assert len(plate.faces) > 10_000
    import app.risks.thickness as thickness
    old = thickness.MAX_RAYS
    thickness.MAX_RAYS = 2_000
    try:
        risks = found(run(plate), RiskType.thin_wall)
    finally:
        thickness.MAX_RAYS = old
    assert risks and risks[0].metrics["sampled"] is True


# ------------------------------------------------------- Requirements 10-12 ---

def test_ball_touches_at_a_point():
    report = run(SAMPLES["10_ball.stl"][0]())
    assert found(report, RiskType.bed_adhesion, Severity.critical)
    assert not found(report, RiskType.tipping)


def test_small_contact_warns():
    # A cone point-up has a big base; point-down it stands on a tiny flat.
    pts = [(x, y, 0) for x in (0, 4) for y in (0, 4)] + [(x, y, 30) for x in (-18, 22) for y in (-18, 22)]
    report = run(trimesh.convex.convex_hull(np.asarray(pts, float)))
    assert found(report, RiskType.bed_adhesion, Severity.warning)


def test_lying_pin_does_not_wobble():
    assert found(run(SAMPLES["04_tall_pin.stl"][0]()), RiskType.tipping)
    assert not found(run(SAMPLES["04_tall_pin.stl"][0](), ON_SIDE), RiskType.tipping)


def test_leaning_part_tips_over():
    # An L that stands on a small foot with its weight far to one side.
    leaning = trimesh.boolean.union([box((5, 10, 5)), box((60, 10, 5), at=(0, 0, 5))], engine="manifold")
    leaning = trimesh.boolean.union([leaning, box((10, 10, 20), at=(50, 0, 10))], engine="manifold")
    assert found(run(leaning), RiskType.tipping, Severity.critical)


@pytest.mark.parametrize("tendency, severity", [("low", Severity.info), ("high", Severity.warning)])
def test_warping_depends_on_material(tendency, severity):
    report = run(box((100, 20, 5)), setup=PrintSetup(warp_tendency=tendency))
    assert found(report, RiskType.warping, severity)
