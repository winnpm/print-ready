"""Property-based tests for spec 03."""
import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from app.geometry import placed
from app.planning.orient import find_orientations, rotation_to_down
from app.planning.rules import SETTINGS, Facts, apply_rules
from app.planning.settings import settings_hash
from app.profiles import materials, printers
from app.risks import PrintSetup
from app.schemas import INFILL_PATTERNS, PartContext, PrintSettings

from .conftest import SAMPLES

FAST = settings(max_examples=40, deadline=None)

directions = st.tuples(*[st.floats(-1, 1, allow_nan=False)] * 3).filter(lambda v: np.linalg.norm(v) > 1e-3)
setting_values = st.fixed_dictionaries({
    "infill_percent": st.integers(0, 100), "walls": st.integers(1, 10), "top_layers": st.integers(0, 20),
    "bottom_layers": st.integers(0, 20), "infill_pattern": st.sampled_from(INFILL_PATTERNS),
    "supports": st.sampled_from(["off", "bed_only", "everywhere"]),
    "adhesion": st.sampled_from(["none", "skirt", "brim", "raft"]),
})
fields = st.sampled_from(["infill_percent", "walls", "top_layers", "bottom_layers"])
uses = st.sampled_from([None, "decorative", "everyday", "load_bearing"])
envs = st.sampled_from([None, "indoors", "outdoors", "hot"])
prios = st.sets(st.sampled_from(["speed", "strength", "looks", "save_material"]))


@FAST
@given(directions)
def test_rotation_to_down_is_a_proper_rotation(d):
    r = rotation_to_down(np.asarray(d))
    assert np.allclose(r @ r.T, np.eye(3), atol=1e-9) and np.isclose(np.linalg.det(r), 1.0)
    assert np.allclose(r @ (np.asarray(d) / np.linalg.norm(d)), [0, 0, -1], atol=1e-9)


@FAST
@given(setting_values, fields)
def test_hash_is_stable_and_sensitive(values, field):
    s = PrintSettings(**values)
    assert settings_hash(s, "m") == settings_hash(PrintSettings(**values), "m")
    bumped = values[field] + 1 if values[field] < 10 else values[field] - 1
    assert settings_hash(s, "m") != settings_hash(s.model_copy(update={field: bumped}), "m")


@settings(max_examples=12, deadline=None)
@given(st.sampled_from(sorted(n for n in SAMPLES if n != "09_too_big.stl")))
def test_candidates_that_say_they_fit_do_fit(name):
    mesh = SAMPLES[name][0]()
    setup = PrintSetup(bed_mm=(220, 220, 250))
    for c in find_orientations(mesh, setup, limit=10):
        r = np.asarray(c.rotation)
        assert np.allclose(r @ r.T, np.eye(3), atol=1e-6) and np.isclose(np.linalg.det(r), 1.0)
        ext = placed(mesh, r).extents
        assert c.fits == bool(np.all(ext <= np.asarray(setup.bed_mm) + 1e-6))


@FAST
@given(uses, envs, prios, st.booleans(), st.sampled_from(printers()), st.sampled_from(materials()))
def test_rules_always_give_valid_settings(use, env, prio, flexible, printer, material):
    facts = Facts(printer=printer, material=material, use=use, environment=env, priorities=prio, flexible=flexible)
    values = {rule.setting: v for rule, v in apply_rules(facts)}
    assert set(values) == set(SETTINGS)
    PrintSettings(**values)  # raises if any value is out of range


@FAST
@given(uses, envs, prios, st.booleans(), st.sampled_from(printers()))
def test_ranking_covers_every_material(use, env, prio, flexible, printer):
    from app.planning.recommend import rank_materials
    ranking = rank_materials(PartContext(use=use, environment=env, priorities=sorted(prio), flexible=flexible),
                             printer, materials())
    assert sorted(f.material_id for f in ranking) == sorted(m.id for m in materials())
    assert [f.score for f in ranking] == sorted((f.score for f in ranking), reverse=True)
