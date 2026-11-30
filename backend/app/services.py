"""Every operation on workspaces, profiles and jobs. Routes, the assistant and the MCP server all call these."""
from __future__ import annotations

import logging
import re
import shutil
from pathlib import PurePath
from typing import Any

import numpy as np
from pydantic import ValidationError

from . import profiles as prof
from .config import load_settings
from .db import Database, Workspace
from .geometry import GeometryError, guess_units, load_model, measure, placed, repair, scaled
from .geometry.cut import cut as cut_mesh
from .geometry.cut import plane_range
from .planning.orient import rotation_to_down
from .jobs import MAX_COPIES, MAX_PARTS, Job, Part, SaverChange, Savings, UndoEntry
from .planning.plate import PlatePart, arrange, footprint, plate_checks
from .planning import saver as saver_rules
from .limits import heavy
from .limits import (JOBS_PER_WORKSPACE, SLICES_PER_WORKSPACE_HOUR, UPLOADS_PER_WORKSPACE_HOUR,
                     WORKSPACE_IDLE_DAYS, WORKSPACES_PER_ADDRESS_HOUR, limiter)
from .planning.orient import find_orientations
from .planning.recommend import recommend as run_recommend
from .planning.settings import print_setup, settings_hash
from .planning.slicer import GCODE_NAME, PlateItem, slice_plate
from .profiles import BadProfile, UnknownProfile
from .risks import CheckContext, PrintSetup
from .risks import analyze as run_analyze
from .risks.engine import summarize
from .schemas import (IDENTITY, MaterialProfile, OrientationCandidate, PartContext, PrinterProfile, PrintSettings,
                      RepairReport, Risk, RiskReport, Severity)
from .store import COMPUTED, GCODE, MESH, TOOLPATH, UNDO_DIR, VIEW, Conflict, NotFound, Store

log = logging.getLogger(__name__)
SETTINGS = load_settings()
db = Database(SETTINGS.data_dir / "printready.db")
store = Store(SETTINGS.data_dir)
MAX_NAME = 80


class BadRequest(ValueError):
    """Input that cannot be used. The message says why, in plain language."""


# ============================================================= workspaces ===

def create_workspace(client: str) -> tuple[Workspace, str]:
    limiter.hit(f"ws:{client}", WORKSPACES_PER_ADDRESS_HOUR, "new workspaces from this address")
    return db.create_workspace()


def workspace_for_token(token: str) -> Workspace | None:
    return db.workspace_for_token(token) if token else None


def update_workspace(ws: Workspace, currency: str | None, prices: dict[str, float] | None) -> Workspace:
    if currency is not None:
        currency = currency.strip()[:8]
        if not currency:
            raise BadRequest("The currency label cannot be empty.")
    if prices is not None:
        known = {m.id for m in _materials(ws)}
        bad = [k for k, v in prices.items() if k not in known or not isinstance(v, (int, float)) or v < 0]
        if bad:
            raise BadRequest(f"Prices must be numbers of 0 or more for known materials: {', '.join(bad)}.")
    db.update_workspace(ws.id, currency, prices)
    return Workspace(id=ws.id, currency=currency or ws.currency, prices=prices if prices is not None else ws.prices)


def remove_idle_workspaces() -> int:
    """Delete workspaces nobody has used for WORKSPACE_IDLE_DAYS, with their jobs."""
    gone = db.expired_workspaces(WORKSPACE_IDLE_DAYS * 86400)
    for ws_id in gone:
        for job_id in db.job_ids(ws_id):
            store.delete(job_id)
        db.delete_workspace(ws_id)
    return len(gone)


# =============================================================== profiles ===

def _custom_printers(ws: Workspace | None) -> dict[str, PrinterProfile]:
    if ws is None:
        return {}
    return {d["id"]: PrinterProfile(**d) for d in db.profiles(ws.id, "printer")}


def _custom_materials(ws: Workspace | None) -> dict[str, MaterialProfile]:
    if ws is None:
        return {}
    return {d["id"]: MaterialProfile(**d) for d in db.profiles(ws.id, "material")}


def _priced(ws: Workspace | None, m: MaterialProfile) -> MaterialProfile:
    if ws is not None and m.id in ws.prices:
        return m.model_copy(update={"price_per_kg": float(ws.prices[m.id])})
    return m


def _materials(ws: Workspace | None) -> list[MaterialProfile]:
    return [_priced(ws, m) for m in [*prof.materials(), *_custom_materials(ws).values()]]


def list_profiles(ws: Workspace | None) -> dict[str, Any]:
    return {"printers": [*prof.printers(), *_custom_printers(ws).values()], "materials": _materials(ws),
            "currency": ws.currency if ws else "USD"}


def add_printer(ws: Workspace, data: dict[str, Any]) -> PrinterProfile:
    try:
        p = prof.make_custom_printer(data)
    except BadProfile as exc:
        raise BadRequest(str(exc)) from exc
    db.save_profile(ws.id, "printer", p.id, p.model_dump())
    return p


def add_material(ws: Workspace, data: dict[str, Any]) -> MaterialProfile:
    try:
        m = prof.make_custom_material(data)
    except BadProfile as exc:
        raise BadRequest(str(exc)) from exc
    db.save_profile(ws.id, "material", m.id, m.model_dump())
    return m


def profiles_for(ws: Workspace, s: PrintSettings) -> tuple[PrinterProfile, MaterialProfile]:
    try:
        p = prof.printer(s.printer_id, _custom_printers(ws))
        m = _priced(ws, prof.material(s.material_id, _custom_materials(ws)))
    except UnknownProfile as exc:
        raise BadRequest(str(exc)) from exc
    return p, m


def _plate_key(job: Job) -> list[Any]:
    return [[q.part_id, q.model_key, q.rotation, q.positions] for q in job.parts]


def _rehash(ws: Workspace, job: Job) -> None:
    """Recompute the hashes results are tied to. Profile contents count, so editing a custom profile or a price
    makes old results stale. Every part's mesh, rotation and copy positions count too; the rotation in the
    settings is the selected part's, so it is left out (selecting another part changes nothing)."""
    job.sync()
    p, m = profiles_for(ws, job.settings)
    flat = job.settings.model_copy(update={"rotation": IDENTITY})
    job.settings_hash = settings_hash(flat, "plate", [p.model_dump(), m.model_dump(), ws.currency, _plate_key(job)])
    orient = job.settings.model_copy(update={"rotation": PrintSettings().rotation})
    job.orientation_key = settings_hash(orient, job.model_key, [p.model_dump(), m.model_dump()])


# =================================================================== jobs ===

def _owned(ws: Workspace, job_id: str) -> Job:
    if db.job_owner(job_id) != ws.id:
        raise NotFound()
    return store.load(job_id)


def _index(job: Job) -> None:
    db.index_job(job.job_id, job.workspace_id, job.name, job.created, job.updated, job.summary())


def _clean_name(filename: str) -> str:
    stem = PurePath(filename or "part").stem
    return (re.sub(r"[_\s]+", " ", stem).strip() or "Part")[:MAX_NAME]


@heavy
def upload(ws: Workspace, filename: str, data: bytes) -> Job:
    if len(db.job_ids(ws.id)) >= JOBS_PER_WORKSPACE:
        raise Conflict(f"You have {JOBS_PER_WORKSPACE} parts, the most a workspace can hold. Delete one first.")
    limiter.hit(f"upload:{ws.id}", UPLOADS_PER_WORKSPACE_HOUR, "uploads")
    model = load_model(filename, data, SETTINGS.max_upload_bytes, SETTINGS.max_triangles or None)  # GeometryError -> 400 / 413
    fixed, report = repair(model.mesh)
    job_id = store.new_id()
    printer_id = prof.GENERIC_PRINTER
    p = prof.printer(printer_id)
    job = Job(job_id=job_id, workspace_id=ws.id, name=_clean_name(filename), filename=PurePath(filename).name[:120],
              source_format=model.source_format, stats=measure(fixed),
              units=guess_units(measure(fixed).size, model.units_known), repair=report, model_key="",
              settings=PrintSettings(printer_id=printer_id, nozzle_mm=p.default_nozzle_mm))
    ext = "stp" if model.source_format == "step" else model.source_format
    store.create(job, f"original.{ext}", data, fixed)
    job.stats = measure(store.mesh(job))
    _rehash(ws, job)
    job.results.risks = _scan(ws, job)
    store.update(job.job_id, lambda j: _copy_into(j, job))
    job = store.load(job.job_id)
    _index(job)
    return job


SAMPLE_PATTERN = re.compile(r"^[0-9]{2}_[a-z0-9_]+\.(stl|3mf|obj|step|stp)$")


def _samples_dir():
    return SETTINGS.samples_dir


def list_samples() -> list[dict[str, str]]:
    """The bundled sample models, each with a readable name ("02_overhang_wedge.stl" -> "Overhang wedge")."""
    folder = _samples_dir()
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.iterdir()):
        if SAMPLE_PATTERN.match(path.name):
            words = path.stem.split("_", 1)[1].replace("_", " ")
            out.append({"file": path.name, "label": words[:1].upper() + words[1:]})
    return out


def upload_sample(ws: Workspace, name: str) -> Job:
    if not SAMPLE_PATTERN.match(name) or name not in {s["file"] for s in list_samples()}:
        raise NotFound("sample")
    return upload(ws, name, (_samples_dir() / name).read_bytes())


def _copy_into(target: Job, source: Job) -> None:
    for name in ("stats", "settings_hash", "orientation_key", "results", "model_key", "view_simplified"):
        setattr(target, name, getattr(source, name))


def list_jobs(ws: Workspace) -> list[dict[str, Any]]:
    return db.jobs(ws.id)


def get_job(ws: Workspace, job_id: str) -> Job:
    """The job, with its hashes recomputed against the current profiles and prices (not saved), so results
    computed before a price or custom-profile change show as stale."""
    job = _owned(ws, job_id)
    _rehash(ws, job)
    return job


def delete_job(ws: Workspace, job_id: str) -> None:
    _owned(ws, job_id)
    store.delete(job_id)
    db.unindex_job(job_id)


def _save(ws: Workspace, job: Job) -> Job:
    _rehash(ws, job)
    job = store.save(job)
    _index(job)
    return job


def rename(ws: Workspace, job_id: str, name: str, version: int) -> Job:
    job = _versioned(ws, job_id, version)
    name = " ".join(name.split())[:MAX_NAME]
    if not name:
        raise BadRequest("The name cannot be empty.")
    job.name = name
    if len(job.parts) == 1:
        job.parts[0].name = name
    return _save(ws, job)


# ================================================================== undo ===

UNDO_LIMIT = 20
UNDO_FIELDS = {"settings", "context", "settings_reviewed", "material_chosen", "parts", "selected"}
SETTING_WORDS = {"printer_id": "printer", "material_id": "material", "nozzle_mm": "nozzle", "layer_mm": "layer height",
                 "infill_percent": "infill", "infill_pattern": "infill pattern", "walls": "walls",
                 "top_layers": "top layers", "bottom_layers": "bottom layers", "supports": "supports",
                 "support_angle_deg": "support angle", "adhesion": "bed adhesion", "rotation": "turning the part"}
SETTING_UNITS = {"infill_percent": "%", "layer_mm": " mm", "nozzle_mm": " mm", "support_angle_deg": "°"}


def _setup(job: Job) -> dict[str, Any]:
    job.sync()
    return job.model_dump(mode="json", include=UNDO_FIELDS)


def describe_change(before: PrintSettings, after: PrintSettings) -> str:
    """'infill 40%, walls 4' for the fields that differ."""
    a, b = before.model_dump(mode="json"), after.model_dump(mode="json")
    out = []
    for k in SETTING_WORDS:
        if a.get(k) == b.get(k):
            continue
        if k == "rotation":
            out.append("turning the part")
        else:
            v = b[k]
            out.append(f"{SETTING_WORDS[k]} {str(v).replace('_', ' ')}{SETTING_UNITS.get(k, '')}")
    return ", ".join(out)


def _remember(job: Job, before: dict[str, Any], label: str, meshes: tuple[str, ...] = ()) -> None:
    """Put the setup from before a change on the undo stack. `meshes` were backed up by `_backup_meshes`."""
    n = max((e.n for e in job.undo), default=0) + 1
    if meshes:
        folder = store.path(job.job_id, UNDO_DIR) / str(n)
        folder.mkdir(parents=True, exist_ok=True)
        for part in meshes:
            shutil.copyfile(store.part_dir(job.job_id, part) / MESH, folder / f"{part}.stl")
    job.undo.append(UndoEntry(n=n, label=label, state=before, meshes=list(meshes)))
    while len(job.undo) > UNDO_LIMIT:
        old = job.undo.pop(0)
        shutil.rmtree(store.path(job.job_id, UNDO_DIR) / str(old.n), ignore_errors=True)


def undo(ws: Workspace, job_id: str, version: int) -> Job:
    job = _versioned(ws, job_id, version)
    if not job.undo:
        raise BadRequest("There is nothing to undo.")
    entry = job.undo.pop()
    restored = Job.model_validate({**job.model_dump(mode="json", exclude=COMPUTED), **entry.state})
    if "parts" in entry.state:
        restored.pull()  # the top-level fields mirror the restored selected part
    folder = store.path(job_id, UNDO_DIR) / str(entry.n)
    for pid in entry.meshes:
        if pid not in {q.part_id for q in restored.parts}:
            continue
        store.write_mesh(restored, store.read_mesh_file(folder / f"{pid}.stl"), pid)
        if "parts" not in entry.state:  # an entry saved before parts existed: measure again
            restored.stats = measure(store.mesh(restored))
            restored.units = guess_units(restored.stats.size, restored.source_format == "step")
    _rehash(ws, restored)
    restored.results.risks = _scan(ws, restored)
    job = _save(ws, restored)
    shutil.rmtree(folder, ignore_errors=True)
    return job


def _versioned(ws: Workspace, job_id: str, version: int) -> Job:
    job = _owned(ws, job_id)
    if job.version != version:
        raise Conflict("This part was changed somewhere else. Reload it and try again.")
    return job


def update_settings(ws: Workspace, job_id: str, changes: dict[str, Any], version: int,
                    label: str | None = None) -> Job:
    job = _versioned(ws, job_id, version)
    before, old = _setup(job), job.settings
    unknown = sorted(set(changes) - set(PrintSettings.model_fields))
    if unknown:
        raise BadRequest(f"Unknown settings: {', '.join(unknown)}.")
    try:
        job.settings = PrintSettings.model_validate({**job.settings.model_dump(), **changes})
    except ValidationError as exc:
        raise BadRequest(_first_error(exc)) from exc
    if "printer_id" in changes and "nozzle_mm" not in changes:
        p, _ = profiles_for(ws, job.settings)
        if job.settings.nozzle_mm not in p.nozzles_mm:
            job.settings = job.settings.model_copy(update={"nozzle_mm": p.default_nozzle_mm})
    profiles_for(ws, job.settings)  # unknown printer or material -> 400
    if set(changes) - {"rotation"}:
        job.settings_reviewed = True
    if "material_id" in changes:
        job.material_chosen = True
    what = describe_change(old, job.settings)
    if what:
        _remember(job, before, label or what.replace("turning the part", f"turning {_who(job) or 'the part '}".rstrip()))
    if job.settings.rotation != old.rotation or job.settings.printer_id != old.printer_id:
        _arrange(ws, job)
    return _save(ws, job)


def update_context(ws: Workspace, job_id: str, context: dict[str, Any], version: int) -> Job:
    job = _versioned(ws, job_id, version)
    before = _setup(job)
    try:
        job.context = PartContext.model_validate(context)
    except ValidationError as exc:
        raise BadRequest(_first_error(exc)) from exc
    if job.context.model_dump(mode="json") != before["context"]:
        _remember(job, before, "what the part is for")
    return _save(ws, job)


@heavy
def scale(ws: Workspace, job_id: str, factor: float, version: int) -> Job:
    job = _versioned(ws, job_id, version)
    try:
        mesh = scaled(store.mesh(job), factor)
    except GeometryError as exc:
        raise BadRequest(str(exc)) from exc
    _remember(job, _setup(job), f"scaling {_who(job)}by {factor:g}", meshes=(job.selected,))
    store.write_mesh(job, mesh)
    stored = store.mesh(job)
    job.stats = measure(stored)
    job.units = guess_units(job.stats.size, job.source_format == "step")
    job.results.orientations = None
    _arrange(ws, job)
    _rehash(ws, job)
    job.results.risks = _scan(ws, job)
    return _save(ws, job)


# ============================================================ slow steps ===

_FOOTPRINTS: dict[str, tuple[float, float]] = {}
_ORDER = {Severity.critical: 0, Severity.warning: 1, Severity.info: 2}


def _footprint(job: Job, part: Part) -> tuple[float, float]:
    key = f"{part.model_key}:{part.rotation}"
    if key not in _FOOTPRINTS:
        if len(_FOOTPRINTS) > 512:
            _FOOTPRINTS.clear()
        _FOOTPRINTS[key] = footprint(store.mesh(job, part), part.rotation)
    return _FOOTPRINTS[key]


def _bed(ws: Workspace, job: Job) -> tuple[float, float]:
    p, _ = profiles_for(ws, job.settings)
    return float(p.build_mm[0]), float(p.build_mm[1])


def _arrange(ws: Workspace, job: Job, everything: bool = False) -> None:
    """Place every copy that was not moved by hand (or every copy, with `everything`)."""
    job.sync()
    for q in job.parts:
        q.positions = (list(q.positions) + [(0.0, 0.0)] * q.copies)[:q.copies]
        q.pinned = (list(q.pinned) + [False] * q.copies)[:q.copies]
        if everything:
            q.pinned = [False] * q.copies
    placed_at = arrange([_footprint(job, q) for q in job.parts], [q.positions for q in job.parts],
                        [q.pinned for q in job.parts], _bed(ws, job))
    for q, spots in zip(job.parts, placed_at):
        q.positions = spots


@heavy
def _scan_part(job: Job, part: Part, s: PrintSettings, p: PrinterProfile, m: MaterialProfile,
               key: str) -> RiskReport:
    mesh = store.mesh(job, part)
    report = run_analyze(mesh, part.rotation, print_setup(p, m, s), part.units, part.repair, key)
    face_map = store.view_map(job.job_id, part.part_id) if part.view_simplified else None
    if face_map is not None:
        n_faces = len(mesh.faces)
        for risk in report.risks:
            wanted = np.zeros(n_faces, dtype=bool)
            wanted[np.asarray(risk.face_indices, dtype=np.int64)] = True
            risk.display_face_indices = np.flatnonzero(wanted[face_map]).tolist()  # view faces mapped into the risk
    return report


def _scan(ws: Workspace, job: Job, settings: PrintSettings | None = None) -> RiskReport:
    """Check every part (each in its own rotation) and the plate. A part's report is cached by its setup, so
    moving a copy or changing another part does not check this one again. With `settings`, checks those
    settings instead of the job's (for the material saver)."""
    job.sync()
    s = job.settings if settings is None else settings
    p, m = profiles_for(ws, s)
    many = len(job.parts) > 1
    found: list[Risk] = []
    not_checked: list[str] = []
    for part in job.parts:
        ps = s.model_copy(update={"rotation": part.rotation})
        key = settings_hash(ps, part.model_key, [p.model_dump(), m.model_dump(), part.units.model_dump(mode="json"),
                                                 part.repair.model_dump(mode="json")])
        report = store.cached_risks(job.job_id, key)
        if report is None:
            report = _scan_part(job, part, ps, p, m, key)
            store.cache_risks(job.job_id, key, report)
        for risk in report.risks:
            risk.part_id = part.part_id
            if part.part_id != "p0":
                risk.id = f"{part.part_id}-{risk.id}"
            if many:
                risk.title = f"{part.name}: {risk.title}"
            found.append(risk)
        not_checked += [f"{part.name}: {x}" if many else x for x in report.not_checked]
    plate = plate_checks([PlatePart(q.part_id, q.name, _footprint(job, q), list(q.positions)) for q in job.parts],
                         (float(p.build_mm[0]), float(p.build_mm[1])))
    for n, risk in enumerate(plate):
        risk.id = f"{risk.type.value}-{sum(1 for r in plate[:n + 1] if r.type == risk.type)}"
    found += plate
    found.sort(key=lambda r: _ORDER[r.severity])
    return RiskReport(risks=found, summary=summarize(found, not_checked),
                      settings_hash=job.settings_hash if settings is None else "", not_checked=not_checked)


def analyze(ws: Workspace, job_id: str) -> Job:
    job = _owned(ws, job_id)
    _rehash(ws, job)
    report = _scan(ws, job)
    job = store.update(job_id, lambda j: setattr(j.results, "risks", report))
    _index(job)
    return job


@heavy
def orientations(ws: Workspace, job_id: str) -> list[OrientationCandidate]:
    job = _owned(ws, job_id)
    _rehash(ws, job)
    if job.results.orientations is not None and job.results.orientations_key == job.orientation_key:
        found = job.results.orientations
    else:
        p, m = profiles_for(ws, job.settings)
        found = find_orientations(store.mesh(job), print_setup(p, m, job.settings), job.settings.rotation)
        key = job.orientation_key

        def keep(j: Job) -> None:
            j.results.orientations, j.results.orientations_key = found, key
        store.update(job_id, keep)
    current = np.asarray(job.settings.rotation).T @ np.array([0.0, 0.0, -1.0])
    return [c.model_copy(update={"current": bool(float(current @ np.asarray(c.down)) > 0.9986)}) for c in found]


def recommend(ws: Workspace, job_id: str, material_chosen: bool | None = None) -> Job:
    job = _owned(ws, job_id)
    _rehash(ws, job)
    risks = job.results.risks if job.results.risks and job.results.risks.settings_hash == job.settings_hash else None
    if risks is None:
        risks = _scan(ws, job)
    p, _ = profiles_for(ws, job.settings)
    chosen = job.material_chosen if material_chosen is None else material_chosen
    rec = run_recommend(risks, job.stats, job.context, p, _materials(ws), job.settings, chosen)

    def apply(j: Job) -> None:
        before = _setup(j)
        j.settings = rec.settings.model_copy(update={"rotation": j.settings.rotation})
        if j.model_dump(mode="json", include=UNDO_FIELDS) != before or not j.settings_reviewed:
            _remember(j, before, "recommended settings")
        j.settings_reviewed = True
        _rehash(ws, j)
        j.results.recommendation, j.results.recommendation_hash = rec, j.settings_hash
    job = store.update(job_id, apply)
    # The settings changed, so check the risks again for the new layer height and material limits.
    report = _scan(ws, job)
    job = store.update(job_id, lambda j: setattr(j.results, "risks", report))
    _index(job)
    return job


def _plate_items(job: Job) -> list[PlateItem]:
    job.sync()
    return [PlateItem(q.part_id, q.name, store.mesh(job, q), q.rotation, list(q.positions)) for q in job.parts]


@heavy
def slice_job(ws: Workspace, job_id: str) -> Job:
    job = _owned(ws, job_id)
    limiter.hit(f"slice:{ws.id}", SLICES_PER_WORKSPACE_HOUR, "slices")
    store.start(job_id, "sliced")
    try:
        _rehash(ws, job)
        p, m = profiles_for(ws, job.settings)
        est, path = slice_plate(_plate_items(job), p, m, job.settings, store.dir(job_id), job.settings_hash,
                                ws.currency)
        if path is not None:
            store.path(job_id, TOOLPATH).write_bytes(path.to_bytes())
        else:
            store.path(job_id, TOOLPATH).unlink(missing_ok=True)

        def keep(j: Job) -> None:
            j.results.estimate = est
            j.results.toolpath_hash = est.settings_hash if path is not None else ""
        job = store.update(job_id, keep)
    finally:
        store.finish(job_id)
    _index(job)
    return job


# =================================================================== cut ===

SIDE_WORDS = {"x": ("left", "right"), "y": ("front", "back"), "z": ("bottom", "top")}
FLAT_BASE_GAIN = 1.2   # turn a piece onto its cut face when that face is this much bigger than its current base


def _base_area(mesh: Any, rotation: Any, layer_mm: float) -> float:
    return float(CheckContext(placed(mesh, rotation), PrintSetup(layer_mm=layer_mm)).footprint.area)


def _stand(piece: Any, outward: Any, rotation: Any, cut_area: float, layer_mm: float) -> Any:
    """The cut face points away from the piece. Stand the piece on it if that gives a bigger, flat base."""
    if cut_area > FLAT_BASE_GAIN * _base_area(piece, rotation, layer_mm):
        return tuple(tuple(float(v) for v in row) for row in rotation_to_down(outward))
    return rotation


@heavy
def cut_part(ws: Workspace, job_id: str, axis: str, position_mm: float, keep: str, version: int) -> Job:
    """Cut the selected part with a plane in print position. Keep one side ('lower' or 'upper'), or 'both': the
    upper piece becomes a new part on the plate."""
    job = _versioned(ws, job_id, version)
    if keep not in ("lower", "upper", "both"):
        raise BadRequest("Keep the lower side, the upper side, or both.")
    if keep == "both" and len(job.parts) >= MAX_PARTS:
        raise BadRequest(f"A plate holds up to {MAX_PARTS} parts. Remove one before keeping both pieces.")
    mesh = store.mesh(job)
    try:
        pieces = cut_mesh(mesh, job.settings.rotation, axis, position_mm)
    except GeometryError as exc:
        raise BadRequest(str(exc)) from exc
    low_word, high_word = SIDE_WORDS[axis]
    rotation, layer = job.settings.rotation, job.settings.layer_mm
    before = _setup(job)
    part = job.part()
    if keep == "both":
        label = f"cutting {part.name} in two"
    else:
        label = f"cutting off the {high_word if keep == 'lower' else low_word}"
    _remember(job, before, label, meshes=(job.selected,))
    piece = pieces.upper if keep == "upper" else pieces.lower
    outward = -pieces.normal if keep == "upper" else pieces.normal
    store.write_mesh(job, piece)
    job.settings = job.settings.model_copy(
        update={"rotation": _stand(piece, outward, rotation, pieces.cut_area_mm2, layer)})
    job.stats = measure(store.mesh(job))  # the units guess stays: a cut does not change what units the file is in
    if keep == "both":
        base = part.name
        job.sync()
        part.name = f"{base} ({low_word})"[:MAX_NAME]
        other = Part(part_id=f"p{job.next_part}", name=f"{base} ({high_word})"[:MAX_NAME], filename=job.filename,
                     source_format=job.source_format, stats=job.stats, units=job.units,
                     repair=RepairReport(watertight=bool(pieces.upper.is_watertight)), model_key="",
                     rotation=_stand(pieces.upper, -pieces.normal, rotation, pieces.cut_area_mm2, layer))
        job.next_part += 1
        job.parts.append(other)
        store.write_mesh(job, pieces.upper, other.part_id)
        other.stats = measure(store.mesh(job, other))
    job.results.orientations = None
    _arrange(ws, job)
    _rehash(ws, job)
    job.results.risks = _scan(ws, job)
    job = _save(ws, job)
    log.info("cut job %s on %s at %.1f, kept %s", job_id, axis, position_mm, keep)
    return job


def cut_range(ws: Workspace, job_id: str) -> dict[str, list[float]]:
    job = _owned(ws, job_id)
    mesh = store.mesh(job)
    return {a: [round(v, 2) for v in plane_range(mesh, job.settings.rotation, a)] for a in ("x", "y", "z")}


# ================================================================= parts ===

def _who(job: Job) -> str:
    """'Bracket ' when the plate has several parts (for undo labels), else ''."""
    return f"{job.part().name} " if len(job.parts) > 1 else ""


def _find(job: Job, part_id: str) -> Part:
    try:
        return job.part(part_id)
    except KeyError:
        raise NotFound("part on this plate") from None


def _select(job: Job, part_id: str) -> None:
    if part_id == job.selected:
        return
    job.sync()
    job.selected = part_id
    job.pull()
    job.results.orientations, job.results.orientations_key = None, ""


def _replan(ws: Workspace, job: Job) -> Job:
    """After a plate change: arrange, check again (unchanged parts come from the cache) and save."""
    _arrange(ws, job)
    _rehash(ws, job)
    job.results.risks = _scan(ws, job)
    return _save(ws, job)


@heavy
def add_part(ws: Workspace, job_id: str, filename: str, data: bytes, version: int) -> Job:
    """Add another model to the plate. It becomes the selected part."""
    job = _versioned(ws, job_id, version)
    if len(job.parts) >= MAX_PARTS:
        raise BadRequest(f"A plate holds up to {MAX_PARTS} parts. Remove one first, or start a new job.")
    limiter.hit(f"upload:{ws.id}", UPLOADS_PER_WORKSPACE_HOUR, "uploads")
    model = load_model(filename, data, SETTINGS.max_upload_bytes, SETTINGS.max_triangles or None)  # GeometryError -> 400 / 413
    fixed, report = repair(model.mesh)
    before = _setup(job)
    stats = measure(fixed)
    part = Part(part_id=f"p{job.next_part}", name=_clean_name(filename), filename=PurePath(filename).name[:120],
                source_format=model.source_format, stats=stats, units=guess_units(stats.size, model.units_known),
                repair=report, model_key="")
    job.next_part += 1
    folder = store.part_dir(job_id, part.part_id)
    folder.mkdir(parents=True, exist_ok=True)
    ext = "stp" if model.source_format == "step" else model.source_format
    (folder / f"original.{ext}").write_bytes(data)
    job.parts.append(part)
    store.write_mesh(job, fixed, part.part_id)
    part.stats = measure(store.mesh(job, part))
    _remember(job, before, f"adding {part.name}")
    _select(job, part.part_id)
    return _replan(ws, job)


def add_sample_part(ws: Workspace, job_id: str, name: str, version: int) -> Job:
    if not SAMPLE_PATTERN.match(name) or name not in {x["file"] for x in list_samples()}:
        raise NotFound("sample")
    return add_part(ws, job_id, name, (_samples_dir() / name).read_bytes(), version)


def update_part(ws: Workspace, job_id: str, part_id: str, version: int, name: str | None = None,
                copies: int | None = None) -> Job:
    job = _versioned(ws, job_id, version)
    part = _find(job, part_id)
    before = _setup(job)
    part = _find(job, part_id)
    labels = []
    if name is not None:
        clean = " ".join(name.split())[:MAX_NAME]
        if not clean:
            raise BadRequest("The name cannot be empty.")
        if clean != part.name:
            labels.append(f"renaming {part.name}")
            part.name = clean
            if len(job.parts) == 1:
                job.name = clean
    if copies is not None:
        if not 1 <= copies <= MAX_COPIES:
            raise BadRequest(f"Print 1 to {MAX_COPIES} copies of a part.")
        if copies != part.copies:
            labels.append(f"{copies} {'copy' if copies == 1 else 'copies'} of {part.name}")
            part.copies = copies
    if not labels:
        return job
    _remember(job, before, ", ".join(labels))
    if copies is None:
        _rehash(ws, job)
        job.results.risks = _scan(ws, job)  # titles carry the part's name
        return _save(ws, job)
    return _replan(ws, job)


def remove_part(ws: Workspace, job_id: str, part_id: str, version: int) -> Job:
    """Take a part off the plate. Its files stay until the job is deleted, so undo can bring it back."""
    job = _versioned(ws, job_id, version)
    part = _find(job, part_id)
    if len(job.parts) == 1:
        raise BadRequest("A plate needs at least one part. Delete the whole job from the list instead.")
    before = _setup(job)
    if job.selected == part_id:
        _select(job, next(q.part_id for q in job.parts if q.part_id != part_id))
    job.parts = [q for q in job.parts if q.part_id != part_id]
    _remember(job, before, f"removing {part.name}")
    return _replan(ws, job)


def select_part(ws: Workspace, job_id: str, part_id: str, version: int) -> Job:
    """Choose the part the Orientation card, the cut tool and scaling act on. Not an undo step."""
    job = _versioned(ws, job_id, version)
    _find(job, part_id)
    _select(job, part_id)
    return _save(ws, job)


def move_copy(ws: Workspace, job_id: str, part_id: str, copy: int, x: float, y: float, version: int) -> Job:
    """Put one copy at (x, y) mm from the bed centre. It keeps that spot until the plate is arranged again."""
    job = _versioned(ws, job_id, version)
    part = _find(job, part_id)
    if not 0 <= copy < part.copies:
        raise BadRequest(f"{part.name} has {part.copies} {'copy' if part.copies == 1 else 'copies'}.")
    bx, by = _bed(ws, job)
    if not (np.isfinite(x) and np.isfinite(y)) or abs(x) > bx or abs(y) > by:
        raise BadRequest("That spot is too far from the bed.")
    before = _setup(job)
    part = _find(job, part_id)
    part.positions = list(part.positions)
    part.pinned = list(part.pinned)
    part.positions[copy] = (round(float(x), 2), round(float(y), 2))
    part.pinned[copy] = True
    _remember(job, before, f"moving {part.name}")
    _rehash(ws, job)
    job.results.risks = _scan(ws, job)
    return _save(ws, job)


def arrange_plate(ws: Workspace, job_id: str, version: int) -> Job:
    """Space every copy out again, including copies moved by hand."""
    job = _versioned(ws, job_id, version)
    before = _setup(job)
    _arrange(ws, job, everything=True)
    if _setup(job) != before:
        _remember(job, before, "arranging the plate")
    _rehash(ws, job)
    job.results.risks = _scan(ws, job)
    return _save(ws, job)


# ======================================================== material saver ===

SAVER_DIR = "saver"


def _fresh_estimate(job: Job):
    e = job.results.estimate
    return e if e is not None and e.settings_hash == job.settings_hash else None


@heavy
def material_saver(ws: Workspace, job_id: str) -> Job:
    """Work out lighter settings, check they add no risk, and slice both to show what is saved."""
    job = _owned(ws, job_id)
    _rehash(ws, job)
    if job.results.saver is not None and job.results.saver.settings_hash == job.settings_hash:
        return job
    p, m = profiles_for(ws, job.settings)
    fresh = job.results.risks if job.results.risks and job.results.risks.settings_hash == job.settings_hash else None
    base = fresh or _scan(ws, job)

    trial, kept, dropped = job.settings, [], []
    for prop in saver_rules.proposals(job.settings, job.context, base):
        candidate = PrintSettings.model_validate({**trial.model_dump(), prop.setting: prop.value})
        report = _scan(ws, job, candidate)
        if saver_rules.worse(base, report):
            dropped.append(prop.reason)
            continue
        trial = candidate
        kept.append(prop)

    current = _fresh_estimate(job)
    if current is None:
        job = slice_job(ws, job_id)
        current = job.results.estimate
    preview = job.model_copy(update={"settings": trial})
    _rehash(ws, preview)
    proposed = None
    if kept:
        limiter.hit(f"slice:{ws.id}", SLICES_PER_WORKSPACE_HOUR, "slices")
        folder = store.dir(job_id) / SAVER_DIR
        proposed, path = slice_plate(_plate_items(job), p, m, trial, folder, preview.settings_hash, ws.currency)
        if path is not None:
            (folder / TOOLPATH).write_bytes(path.to_bytes())
    saved_g = (current.filament_g - proposed.filament_g) if proposed else 0.0
    share = saved_g / current.filament_g if current.filament_g > 0 else 0.0
    savings = Savings(
        settings_hash=job.settings_hash, proposed_hash=preview.settings_hash,
        changes=[SaverChange(setting=k.setting, value=getattr(k.value, "value", k.value), reason=k.reason) for k in kept],
        dropped=dropped, current=current, proposed=proposed, saved_g=round(saved_g, 2), saved_share=round(share, 4),
        saved_s=round(current.time_s - proposed.time_s, 1) if proposed else 0.0,
        saved_cost=round(current.cost - proposed.cost, 2) if proposed else 0.0,
        lean=not kept or share < saver_rules.LEAN_SHARE)
    job = store.update(job_id, lambda j: setattr(j.results, "saver", savings))
    _index(job)
    return job


def apply_material_saver(ws: Workspace, job_id: str, version: int) -> Job:
    job = _versioned(ws, job_id, version)
    _rehash(ws, job)
    sv = job.results.saver
    if sv is None or sv.settings_hash != job.settings_hash:
        raise BadRequest("The settings changed since the savings were worked out. Find the savings again.")
    if not sv.changes:
        raise BadRequest("There is nothing to change: the settings are already lean.")
    job = update_settings(ws, job_id, {c.setting: c.value for c in sv.changes}, version, label="the material saver")
    folder = store.dir(job_id) / SAVER_DIR
    if sv.proposed is not None and job.settings_hash == sv.proposed_hash and (folder / GCODE).exists():
        # The proposal was already sliced with exactly these settings: use that slice instead of slicing again.
        shutil.move(str(folder / GCODE), str(store.path(job_id, GCODE)))
        has_path = (folder / TOOLPATH).exists()
        if has_path:
            shutil.move(str(folder / TOOLPATH), str(store.path(job_id, TOOLPATH)))

        def keep(j: Job) -> None:
            j.results.estimate = sv.proposed
            j.results.toolpath_hash = sv.proposed_hash if has_path else ""
        store.update(job_id, keep)
    return analyze(ws, job_id)


# ============================================================== downloads ===

def view_mesh(ws: Workspace, job_id: str, part_id: str | None = None) -> bytes:
    job = _owned(ws, job_id)
    part = _find(job, job.selected if part_id is None else part_id)
    return (store.part_dir(job_id, part.part_id) / VIEW).read_bytes()


def toolpath(ws: Workspace, job_id: str) -> bytes:
    job = _owned(ws, job_id)
    path = store.path(job_id, TOOLPATH)
    if not job.results.toolpath_hash or not path.exists():
        raise NotFound("print preview (slice the part first)")
    return path.read_bytes()


def gcode(ws: Workspace, job_id: str) -> tuple[bytes, str]:
    job = _owned(ws, job_id)
    path = store.path(job_id, GCODE)
    if job.results.estimate is None or not job.results.estimate.gcode_available or not path.exists():
        raise NotFound("G-code (slice the part first)")
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", job.name).strip("_") or "part"
    return path.read_bytes(), f"{safe}.gcode"


def _first_error(exc: ValidationError) -> str:
    err = exc.errors()[0]
    where = ".".join(str(x) for x in err["loc"]) or "value"
    msg = str(err["msg"]).removeprefix("Value error, ")
    return f"{where}: {msg}"


assert GCODE == GCODE_NAME, "the store and the slicer must agree on the G-code file name"
