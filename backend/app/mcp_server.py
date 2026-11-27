"""MCP server: lets an AI IDE (Kiro) check a 3D model for printability, next to the CAD file.

Runs over stdio inside the backend container (see .kiro/settings/mcp.json):
    docker compose run --rm -T --no-deps -v ./:/work:ro backend python -m app.mcp_server

It calls the same services as the web app and the assistant, so all three give the same answers. Nothing is kept:
the server works in a temporary data folder that is removed when it exits. Only files under MCP_MODEL_ROOTS
(default: the bundled samples and the mounted project) can be read.
"""
from __future__ import annotations

import atexit
import os
import re
import shutil
import sys
import tempfile

# The job store and database read DATA_DIR when `app` is imported, so set it first (unless tests already did).
if "app.services" not in sys.modules:
    _TMP = tempfile.mkdtemp(prefix="printready-mcp-")
    os.environ["DATA_DIR"] = _TMP
    atexit.register(shutil.rmtree, _TMP, ignore_errors=True)

from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

from mcp.server.fastmcp import FastMCP  # noqa: E402

from . import services  # noqa: E402
from .agent.tools import estimate_of, risks_of, status_of  # noqa: E402
from .geometry import GeometryError  # noqa: E402
from .geometry.load import file_format  # noqa: E402

MODEL_EXTENSIONS = {".stl", ".3mf", ".obj", ".step", ".stp"}
MAX_LISTED = 200
mcp = FastMCP("printready")


def roots() -> list[Path]:
    return [Path(p).resolve() for p in os.environ.get("MCP_MODEL_ROOTS", "/srv/samples:/work").split(":") if p]


def resolve(path: str) -> Path:
    """The real path of an allowed model file, or ValueError saying why not."""
    allowed = roots()
    raw = Path(path).expanduser()
    candidates = [raw] if raw.is_absolute() else [r / raw for r in allowed]
    for candidate in candidates:
        real = candidate.resolve()  # follows symbolic links and '..'
        if not any(real == r or r in real.parents for r in allowed):
            continue
        if real.suffix.lower() not in MODEL_EXTENSIONS:
            raise ValueError("Only STL, 3MF, OBJ and STEP files can be checked.")
        if real.is_file():
            return real
    names = ", ".join(str(r) for r in allowed)
    raise ValueError(f"{path} is not a model file inside the folders this server may read ({names}). "
                     "Use list_models to see what is there.")


# Plain keyword rules from free text to the app's part context. The result says how the text was read.
_KEYWORDS: list[tuple[str, str, Any]] = [
    (r"\b(outdoor|outside|garden|balcony|patio|sun|rain|weather)\b", "environment", "outdoors"),
    (r"\b(car|dashboard|hot|heat|heater|engine|oven)\b", "environment", "hot"),
    (r"\b(indoor|inside|desk|shelf|room)\b", "environment", "indoors"),
    (r"\b(bracket|hook|mount|holds?|holding|load|kg|weight|clamp|hinge|strong)\b", "use", "load_bearing"),
    (r"\b(decor|decoration|decorative|figurine|ornament|display|model|statue)\b", "use", "decorative"),
    (r"\b(case|holder|organi[sz]er|box|tool|toy|handle|knob)\b", "use", "everyday"),
    (r"\b(bend|bendy|flexible|soft|rubber|gasket|phone case)\b", "flexible", True),
    (r"\b(fast|quick|quickly|asap|soon)\b", "priority", "speed"),
    (r"\b(strong|strength|sturdy|tough)\b", "priority", "strength"),
    (r"\b(smooth|pretty|looks|nice|detail|detailed)\b", "priority", "looks"),
    (r"\b(cheap|less plastic|save|light|lightweight)\b", "priority", "save_material"),
]


def read_purpose(text: str) -> dict[str, Any]:
    lowered = text.lower()
    out: dict[str, Any] = {"priorities": []}
    for pattern, key, value in _KEYWORDS:
        if not re.search(pattern, lowered):
            continue
        if key == "priority":
            if value not in out["priorities"]:
                out["priorities"].append(value)
        elif key not in out:  # the first match for a key wins (rules are ordered by how telling they are)
            out[key] = value
    return out


_STATE: dict[str, Any] = {}


def _workspace():
    """One workspace per database (one per server process; tests swap the database)."""
    if _STATE.get("db") is not services.db:
        ws, _ = services.db.create_workspace()
        _STATE.update(db=services.db, ws=ws)
    return _STATE["ws"]


def _profile_ids(ws) -> str:
    listed = services.list_profiles(ws)
    return (f"printers: {', '.join(p.id for p in listed['printers'])}; "
            f"materials: {', '.join(m.id for m in listed['materials'])}")


@mcp.tool()
def list_models() -> list[str]:
    """List the 3D model files this server can check (the bundled samples and the mounted project)."""
    found: list[str] = []
    for root in roots():
        if not root.is_dir():
            continue
        for f in sorted(root.rglob("*")):
            if len(found) >= MAX_LISTED:
                return found
            if f.suffix.lower() in MODEL_EXTENSIONS and f.is_file() and not ({"node_modules", ".git"} & set(f.parts)):
                found.append(str(f))
    return found


@mcp.tool()
def list_profiles() -> dict[str, list[dict[str, str]]]:
    """List the printer and material ids check_model accepts, with their names."""
    listed = services.list_profiles(_workspace())
    return {"printers": [{"id": p.id, "name": p.name} for p in listed["printers"]],
            "materials": [{"id": m.id, "name": m.name} for m in listed["materials"]]}


@mcp.tool()
def check_model(path: str, purpose: str | None = None, printer: str | None = None, material: str | None = None,
                estimate: bool = True, orient: bool = False) -> dict[str, Any]:
    """Check whether a 3D model will print, and how to print it.

    Finds print risks (overhangs, thin walls, warping, tipping, wrong units, mesh holes, sealed cavities, and more),
    recommends FDM settings with a reason for each, and slices it with PrusaSlicer for time, plastic and cost.

    Args:
        path: An STL, 3MF, OBJ or STEP file inside the project or the samples (see list_models). A relative path is
            looked up in each allowed folder.
        purpose: What the part is for, in plain words, e.g. "outdoor shelf bracket holding 2 kg".
        printer: A printer id from list_profiles (default: a generic 220 mm printer).
        material: A material id from list_profiles (default: chosen for the purpose).
        estimate: Slice for time, plastic and cost (a few seconds). False for a quick check.
        orient: Also try the likely ways to stand the part on the bed, and check the best one.
    """
    file = resolve(path)
    ws = _workspace()
    try:
        job = services.upload(ws, file.name, file.read_bytes())
    except GeometryError as exc:
        raise ValueError(f"Could not read the model: {exc}") from exc
    job_id = job.job_id
    try:
        read = read_purpose(purpose) if purpose else None
        if read:
            job = services.update_context(ws, job_id, read, job.version)
        changes = {k: v for k, v in (("printer_id", printer), ("material_id", material)) if v}
        if changes:
            try:
                job = services.update_settings(ws, job_id, changes, job.version)
            except services.BadRequest as exc:
                raise ValueError(f"{exc} Valid ids: {_profile_ids(ws)}.") from exc
        job = services.recommend(ws, job_id)

        orientations = None
        if orient:
            cands = services.orientations(ws, job_id)
            orientations = [{"reason": c.reason, "support_area_mm2": c.support_area_mm2, "height_mm": c.height_mm,
                             "bed_contact_mm2": c.contact_mm2, "fits": c.fits, "was_current": c.current}
                            for c in cands]
            best = next((c for c in cands if c.fits), None)
            if best is not None and not best.current:
                job = services.get_job(ws, job_id)
                services.update_settings(ws, job_id, {"rotation": best.rotation}, job.version)
                job = services.recommend(ws, job_id)  # supports and adhesion depend on the new position

        if estimate:
            job = services.slice_job(ws, job_id)
        job = services.get_job(ws, job_id)
        rec = job.results.recommendation
        return {
            "file": file.name, "format": file_format(file.name),
            "size_mm": [round(v, 1) for v in job.stats.size],
            "units_guess": {"unit": job.units.unit.value, "reason": job.units.reason},
            "mesh_closed": job.repair.watertight,
            "purpose_read_as": job.context.model_dump(mode="json", exclude_defaults=True) if read else None,
            "turned_to_best_orientation": bool(orient and orientations and not orientations[0]["was_current"]),
            "orientations": orientations,
            "settings": job.settings.model_dump(mode="json", exclude={"rotation"}),
            "reasons": [{"setting": r.setting, "value": r.value, "reason": r.reason} for r in rec.reasons] if rec else [],
            "warnings": rec.warnings if rec else [],
            "risks": risks_of(job),
            "estimate": estimate_of(job),
            "status": status_of(job),
        }
    finally:
        services.delete_job(ws, job_id)  # keep nothing


if __name__ == "__main__":
    mcp.run()
