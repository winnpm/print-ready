"""The assistant's tools: thin wrappers over app.services.

Each tool loads the part fresh, calls a service, and returns compact JSON of measured values (the model quotes
these) plus a one-line summary for the conversation. `run_tool` never raises: every failure becomes an error
result the model can read and act on.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .. import services
from ..db import Workspace
from ..jobs import Job
from ..limits import TooMany
from ..planning.recommend import rank_materials as rank
from ..schemas import INFILL_PATTERNS
from ..store import Conflict, NotFound

log = logging.getLogger(__name__)


@dataclass
class ToolOutcome:
    result: dict[str, Any]
    summary: str
    is_error: bool = False
    changed: bool = False   # the part's settings, context, rotation or mesh changed


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoInput(_Strict):
    pass


class OrientationInput(_Strict):
    index: int = Field(ge=0, le=9, description="Index of the candidate from find_orientations")


class ContextInput(_Strict):
    use: Literal["decorative", "everyday", "load_bearing"] | None = None
    environment: Literal["indoors", "outdoors", "hot"] | None = None
    priorities: list[Literal["speed", "strength", "looks", "save_material"]] | None = None
    flexible: bool | None = Field(None, description="The part has to bend")


class SettingsInput(_Strict):
    printer_id: str | None = None
    material_id: str | None = None
    nozzle_mm: float | None = Field(None, ge=0.1, le=1.2)
    layer_mm: float | None = Field(None, ge=0.04, le=0.9)
    infill_percent: int | None = Field(None, ge=0, le=100)
    infill_pattern: Literal[INFILL_PATTERNS] | None = None  # type: ignore[valid-type]
    walls: int | None = Field(None, ge=1, le=10)
    top_layers: int | None = Field(None, ge=0, le=20)
    bottom_layers: int | None = Field(None, ge=0, le=20)
    supports: Literal["off", "bed_only", "everywhere"] | None = None
    adhesion: Literal["none", "skirt", "brim", "raft"] | None = None
    reason: str = Field(min_length=3, max_length=300, description="Why, in one plain sentence, for the user")


class ScaleInput(_Strict):
    factor: float = Field(gt=0, le=1000, description="Multiply every size by this, e.g. 25.4 for inches to mm")
    user_confirmed: bool = Field(description="True only if the user asked to scale by this factor in this chat")


class CopiesInput(_Strict):
    part_id: str = Field(min_length=1, max_length=8, description="Part id from get_plate, e.g. 'p0'")
    copies: int = Field(ge=1, le=50)


# ------------------------------------------------------------- helpers ---

def _r(v: Any, nd: int = 1) -> Any:
    return round(v, nd) if isinstance(v, float) else v


def risks_of(job: Job) -> list[dict[str, Any]]:
    report = job.results.risks
    if report is None:
        return []
    return [{"id": r.id, "type": r.type.value, "severity": r.severity.value, "title": r.title,
             "why": r.explanation, "fix": r.suggestion,
             "numbers": {k: _r(v, 2) for k, v in r.metrics.items()}} for r in report.risks]


def _counts(job: Job) -> str:
    r = job.readiness
    if not r.critical and not r.warnings:
        return "no problems"
    parts = []
    if r.critical:
        parts.append(f"{r.critical} critical")
    if r.warnings:
        parts.append(f"{r.warnings} warning{'s' if r.warnings != 1 else ''}")
    return ", ".join(parts)


def status_of(job: Job) -> dict[str, Any]:
    """Where the part stands now (the state sent at the start of the turn may be out of date)."""
    r = job.readiness
    return {"ready_to_print": r.ready, "critical": r.critical, "warnings": r.warnings,
            "estimate_up_to_date": r.estimate_fresh, "out_of_date": job.stale}


def estimate_of(job: Job) -> dict[str, Any] | None:
    e = job.results.estimate
    if e is None:
        return None
    return {"source": e.source, "rough_reason": e.rough_reason, "print_time_min": round(e.time_s / 60, 1),
            "filament_g": e.filament_g, "part_g": e.part_g, "support_g": e.support_g, "adhesion_g": e.adhesion_g,
            "cost": e.cost, "currency": e.currency, "note": e.note,
            "out_of_date": "estimate" in job.stale}


def _settings(job: Job) -> dict[str, Any]:
    s = job.settings.model_dump(mode="json", exclude={"rotation"})
    s["turned_from_file_orientation"] = job.settings.rotation != ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    return s


def _changed_list(before: dict[str, Any], after: dict[str, Any]) -> str:
    names = {"infill_percent": "infill", "layer_mm": "layer height", "nozzle_mm": "nozzle", "material_id": "material",
             "printer_id": "printer", "top_layers": "top layers", "bottom_layers": "bottom layers",
             "infill_pattern": "infill pattern"}
    units = {"infill_percent": "%", "layer_mm": " mm", "nozzle_mm": " mm"}
    out = [f"{names.get(k, k)} to {after[k]}{units.get(k, '')}" for k in after if before.get(k) != after[k]]
    return ", ".join(out)


# --------------------------------------------------------------- tools ---

def plate_of(job: Job) -> dict[str, Any]:
    """The parts on the plate and the plate's own problems (overlaps, copies off the bed)."""
    risks = job.results.risks.risks if job.results.risks else []
    return {"parts": [{"part_id": q.part_id, "name": q.name, "copies": q.copies,
                       "size_mm": [round(v, 1) for v in q.stats.size], "selected": q.part_id == job.selected,
                       "moved_by_hand": sum(q.pinned)} for q in job.parts],
            "plate_problems": [{"id": r.id, "title": r.title, "fix": r.suggestion} for r in risks
                               if r.type.value.startswith("plate_")]}


def snapshot(ws: Workspace, job: Job) -> dict[str, Any]:
    """The part's state as compact JSON: sent with every user message, and by get_part_overview."""
    p, m = services.profiles_for(ws, job.settings)
    ctx = job.context.model_dump(mode="json", exclude_defaults=True)
    printers = [x.id for x in services.list_profiles(ws)["printers"]]
    materials = [x.id for x in services.list_profiles(ws)["materials"]]
    return {
        "part": {"name": job.name, "file": job.filename, "size_mm": [round(v, 1) for v in job.stats.size],
                 "volume_mm3": round(job.stats.volume_mm3), "pieces": job.stats.bodies,
                 "units_guess": job.units.unit.value, "units_reason": job.units.reason,
                 "mesh_closed": job.repair.watertight},
        "printer": {"id": p.id, "name": p.name, "bed_mm": list(p.build_mm), "enclosed": p.enclosed,
                    "nozzles_mm": p.nozzles_mm, "custom": p.custom},
        "material": {"id": m.id, "name": m.name, "softens_c": m.softens_c, "overhang_limit_deg": m.overhang_limit_deg,
                     "custom": m.custom},
        "settings": _settings(job),
        "what_it_is_for": ctx or "not said yet",
        "risks": risks_of(job) if job.results.risks else "not checked yet",
        "estimate": estimate_of(job) or "not sliced yet",
        "status": status_of(job),
        **({"plate": plate_of(job), "part_shown_above": job.part().name} if len(job.parts) > 1
           or job.parts[0].copies > 1 else {}),
        "available_printer_ids": printers,
        "available_material_ids": materials,
    }


def get_part_overview(ws: Workspace, job_id: str, _: NoInput) -> ToolOutcome:
    return ToolOutcome(snapshot(ws, services.get_job(ws, job_id)), "Looked at the part")


def check_risks(ws: Workspace, job_id: str, _: NoInput) -> ToolOutcome:
    job = services.analyze(ws, job_id)
    report = job.results.risks
    return ToolOutcome({"summary": report.summary if report else "", "risks": risks_of(job),
                        "not_checked": report.not_checked if report else [], "status": status_of(job)},
                       f"Checked print risks: {_counts(job)}")


def find_orientations(ws: Workspace, job_id: str, _: NoInput) -> ToolOutcome:
    cands = services.orientations(ws, job_id)
    out = [{"index": i, "reason": c.reason, "support_area_mm2": c.support_area_mm2, "height_mm": c.height_mm,
            "bed_contact_mm2": c.contact_mm2, "fits": c.fits, "critical": c.critical, "warnings": c.warnings,
            "current": c.current} for i, c in enumerate(cands)]
    return ToolOutcome({"candidates": out}, f"Tried {len(out)} ways to stand the part")


def apply_orientation(ws: Workspace, job_id: str, inp: OrientationInput) -> ToolOutcome:
    cands = services.orientations(ws, job_id)
    if inp.index >= len(cands):
        raise services.BadRequest(f"There are only {len(cands)} candidates (indexes 0 to {len(cands) - 1}).")
    chosen = cands[inp.index]
    if not chosen.fits:
        raise services.BadRequest("That orientation does not fit on the printer.")
    job = services.get_job(ws, job_id)
    services.update_settings(ws, job_id, {"rotation": chosen.rotation}, job.version)
    job = services.analyze(ws, job_id)
    return ToolOutcome({"applied": inp.index, "reason": chosen.reason, "risks": risks_of(job),
                        "status": status_of(job)},
                       f"Turned the part: {chosen.reason}", changed=True)


def update_part_context(ws: Workspace, job_id: str, inp: ContextInput) -> ToolOutcome:
    job = services.get_job(ws, job_id)
    given = inp.model_dump(exclude_none=True)
    if not given:
        raise services.BadRequest("Give at least one of: use, environment, priorities, flexible.")
    merged = {**job.context.model_dump(mode="json"), **given}
    job = services.update_context(ws, job_id, merged, job.version)
    shown = {k: v for k, v in given.items() if v not in (False, [])}
    words = ", ".join(("it must bend" if k == "flexible" else
                       f"{k} {' and '.join(v) if isinstance(v, list) else str(v).replace('_', ' ')}")
                      for k, v in shown.items()) or "what the part is for"
    return ToolOutcome({"context": job.context.model_dump(mode="json")}, f"Noted {words}", changed=True)


def update_settings(ws: Workspace, job_id: str, inp: SettingsInput) -> ToolOutcome:
    changes = inp.model_dump(exclude_none=True, exclude={"reason"})
    if not changes:
        raise services.BadRequest("Give at least one setting to change.")
    job = services.get_job(ws, job_id)
    before = job.settings.model_dump(mode="json")
    if "nozzle_mm" in changes and "layer_mm" not in changes:
        n = changes["nozzle_mm"]
        if not 0.25 * n <= job.settings.layer_mm <= 0.75 * n:
            changes["layer_mm"] = round(round(n * 0.5 / 0.02) * 0.02, 2)
    job = services.update_settings(ws, job_id, changes, job.version)
    job = services.analyze(ws, job_id)
    after = job.settings.model_dump(mode="json")
    diff = _changed_list(before, {k: after[k] for k in changes})
    return ToolOutcome({"settings": _settings(job), "risks": risks_of(job), "status": status_of(job)},
                       f"Changed {diff}" if diff else "Settings already matched", changed=bool(diff))


def recommend_settings(ws: Workspace, job_id: str, _: NoInput) -> ToolOutcome:
    job = services.recommend(ws, job_id)
    rec = job.results.recommendation
    reasons = [{"setting": r.setting, "value": r.value, "reason": r.reason} for r in rec.reasons] if rec else []
    return ToolOutcome({"settings": _settings(job), "reasons": reasons, "warnings": rec.warnings if rec else [],
                        "risks": risks_of(job), "status": status_of(job)},
                       f"Recommended settings ({job.settings.material_id}, {job.settings.layer_mm} mm layers, "
                       f"{job.settings.infill_percent}% infill)", changed=True)


def rank_materials(ws: Workspace, job_id: str, _: NoInput) -> ToolOutcome:
    job = services.get_job(ws, job_id)
    p, _m = services.profiles_for(ws, job.settings)
    base = max(job.stats.size[0], job.stats.size[1])
    fits = rank(job.context, p, services._materials(ws), base)
    return ToolOutcome({"materials": [f.model_dump() for f in fits], "for_context": job.context.model_dump(mode="json")},
                       f"Ranked materials: {fits[0].name} fits best" if fits else "Ranked materials")


def estimate_print(ws: Workspace, job_id: str, _: NoInput) -> ToolOutcome:
    job = services.slice_job(ws, job_id)
    est = estimate_of(job)
    if est is None:
        raise services.BadRequest("The slice gave no estimate.")
    word = "Sliced" if est["source"] == "slicer" else "Made a rough estimate"
    return ToolOutcome({"estimate": est, "status": status_of(job)}, f"{word}: {est['print_time_min']:.0f} min, {est['filament_g']:.1f} g")


def scale_model(ws: Workspace, job_id: str, inp: ScaleInput) -> ToolOutcome:
    if not inp.user_confirmed:
        raise services.BadRequest("Scaling changes the model. Ask the user to confirm the factor first, then call "
                                  "this again with user_confirmed true.")
    job = services.get_job(ws, job_id)
    job = services.scale(ws, job_id, inp.factor, job.version)
    size = [round(v, 1) for v in job.stats.size]
    return ToolOutcome({"size_mm": size, "risks": risks_of(job), "status": status_of(job)},
                       f"Scaled by {inp.factor:g} to {size[0]} x {size[1]} x {size[2]} mm", changed=True)


def savings_of(job: Job) -> dict[str, Any] | None:
    sv = job.results.saver
    if sv is None:
        return None
    return {"changes": [c.model_dump() for c in sv.changes], "left_out_because_they_add_a_risk": sv.dropped,
            "plastic_now_g": sv.current.filament_g, "plastic_after_g": sv.proposed.filament_g if sv.proposed else None,
            "saved_g": sv.saved_g, "saved_percent": round(sv.saved_share * 100, 1),
            "saved_minutes": round(sv.saved_s / 60, 1), "saved_cost": sv.saved_cost, "currency": sv.current.currency,
            "already_lean": sv.lean, "out_of_date": "saver" in job.stale}


def find_material_savings(ws: Workspace, job_id: str, _: NoInput) -> ToolOutcome:
    job = services.material_saver(ws, job_id)
    sv = savings_of(job)
    summary = ("Settings are already lean" if sv["already_lean"] else
               f"Found savings: {sv['saved_g']:.1f} g ({sv['saved_percent']:.0f}%) less plastic")
    return ToolOutcome({"savings": sv}, summary)


def apply_material_savings(ws: Workspace, job_id: str, _: NoInput) -> ToolOutcome:
    job = services.get_job(ws, job_id)
    sv = savings_of(job)
    job = services.apply_material_saver(ws, job_id, job.version)
    return ToolOutcome({"applied": sv, "settings": _settings(job), "status": status_of(job)},
                       f"Applied the material saver ({sv['saved_g']:.1f} g less)", changed=True)


def undo_last_change(ws: Workspace, job_id: str, _: NoInput) -> ToolOutcome:
    job = services.get_job(ws, job_id)
    label = job.undo_label
    if label is None:
        raise services.BadRequest("There is nothing to undo.")
    job = services.undo(ws, job_id, job.version)
    return ToolOutcome({"undid": label, "settings": _settings(job), "risks": risks_of(job), "status": status_of(job),
                        "next_undo": job.undo_label}, f"Undid {label}", changed=True)


def get_plate(ws: Workspace, job_id: str, _: NoInput) -> ToolOutcome:
    job = services.get_job(ws, job_id)
    out = plate_of(job)
    n = sum(q["copies"] for q in out["parts"])
    return ToolOutcome(out, f"Looked at the plate: {len(out['parts'])} part{'s' if len(out['parts']) != 1 else ''}, "
                            f"{n} cop{'ies' if n != 1 else 'y'}")


def set_copies(ws: Workspace, job_id: str, inp: CopiesInput) -> ToolOutcome:
    job = services.get_job(ws, job_id)
    job = services.update_part(ws, job_id, inp.part_id, job.version, copies=inp.copies)
    name = job.part(inp.part_id).name
    return ToolOutcome({"plate": plate_of(job), "status": status_of(job)},
                       f"Set {inp.copies} {'copy' if inp.copies == 1 else 'copies'} of {name}", changed=True)


def arrange_plate(ws: Workspace, job_id: str, _: NoInput) -> ToolOutcome:
    job = services.get_job(ws, job_id)
    job = services.arrange_plate(ws, job_id, job.version)
    out = plate_of(job)
    return ToolOutcome({"plate": out, "status": status_of(job)},
                       "Arranged the plate" + (": some copies still don't fit" if out["plate_problems"] else ""),
                       changed=True)


# ------------------------------------------------------------ registry ---

@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    fn: Callable[[Workspace, str, Any], ToolOutcome]

    def spec(self) -> dict[str, Any]:
        schema = self.input_model.model_json_schema()
        schema.pop("title", None)
        for prop in schema.get("properties", {}).values():
            prop.pop("title", None)
        return {"name": self.name, "description": self.description, "input_schema": schema}


TOOLS = [
    Tool("get_part_overview", "The part's current state: size, units, risks, printer, material, settings, what it "
         "is for, the estimate, and which results are out of date.", NoInput, get_part_overview),
    Tool("check_risks", "Check the part for print problems with the current settings and orientation.", NoInput,
         check_risks),
    Tool("find_orientations", "Try the likely ways to stand the part on the bed; returns candidates, best first.",
         NoInput, find_orientations),
    Tool("apply_orientation", "Stand the part the way of a candidate from find_orientations, then re-check risks.",
         OrientationInput, apply_orientation),
    Tool("update_part_context", "Save what the part is for, where it is used and what matters most. Use the "
         "user's own words to choose. Then call recommend_settings.", ContextInput, update_part_context),
    Tool("update_settings", "Change print settings (printer, material, nozzle, layer height, infill, walls, "
         "layers, supports, adhesion), then re-check risks. Ids come from the part state.", SettingsInput,
         update_settings),
    Tool("recommend_settings", "Recommend every setting from the part's risks and what it is for, and apply them. "
         "Keeps a material the user chose.", NoInput, recommend_settings),
    Tool("rank_materials", "Rank the available materials for this part's use, with a reason each.", NoInput,
         rank_materials),
    Tool("estimate_print", "Slice the part with PrusaSlicer for print time, plastic and cost. Takes a few "
         "seconds.", NoInput, estimate_print),
    Tool("scale_model", "Scale the whole model. Only when the user asked for it in this chat.", ScaleInput,
         scale_model),
    Tool("find_material_savings", "Work out lighter settings that keep what the part needs, and slice both to "
         "measure the plastic, time and cost saved. Does not change anything.", NoInput, find_material_savings),
    Tool("apply_material_savings", "Apply the savings found by find_material_savings. Only after the user agrees.",
         NoInput, apply_material_savings),
    Tool("get_plate", "The parts on the plate (ids, names, copies, sizes) and plate problems such as overlapping "
         "copies or copies off the bed. Settings are shared by every part.", NoInput, get_plate),
    Tool("set_copies", "Set how many copies of a part to print on this plate (1 to 50), then arrange the plate.",
         CopiesInput, set_copies),
    Tool("arrange_plate", "Space every copy out on the bed again, including copies the user moved by hand. Only "
         "when the user asks, or to fix copies that overlap.", NoInput, arrange_plate),
    Tool("undo_last_change", "Take back the most recent change to the part (by the user or by you), when the user "
         "asks to undo or go back.", NoInput, undo_last_change),
]
BY_NAME = {t.name: t for t in TOOLS}
SPECS = [t.spec() for t in TOOLS]


def _friendly(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors()[:4]:
        where = ".".join(str(x) for x in err["loc"]) or "input"
        parts.append(f"{where}: {err['msg']}")
    return "; ".join(parts)


def run_tool(ws: Workspace, job_id: str, name: str, raw: Any) -> ToolOutcome:
    """Validate the model's input and run one tool. Never raises."""
    tool = BY_NAME.get(name)
    label = name.replace("_", " ")
    if tool is None:
        return ToolOutcome({"error": f"There is no tool called {name!r}."}, f"Unknown step {name}", is_error=True)
    try:
        inp = tool.input_model.model_validate(raw if isinstance(raw, dict) else {})
    except ValidationError as exc:
        return ToolOutcome({"error": "invalid_input", "detail": _friendly(exc)}, f"Couldn't {label}: invalid input",
                           is_error=True)
    try:
        return tool.fn(ws, job_id, inp)
    except (services.BadRequest, NotFound, TooMany) as exc:
        return ToolOutcome({"error": str(exc)}, f"Couldn't {label}: {exc}"[:160], is_error=True)
    except Conflict as exc:
        return ToolOutcome({"error": f"{exc} Look at the part again before retrying."},
                           f"Couldn't {label}: the part changed meanwhile", is_error=True)
    except Exception:  # a bug in a deterministic step: tell the model, keep the conversation alive
        log.exception("tool %s failed on job %s", name, job_id)
        return ToolOutcome({"error": "This step failed unexpectedly. Tell the user it did not work and suggest "
                                     "using the cards instead."}, f"Couldn't {label} (internal error)", is_error=True)
