"""Printer and material profiles: the built-in ones from JSON, plus custom ones the user adds."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from ..schemas import MaterialProfile, PrinterProfile

HERE = Path(__file__).resolve().parent
GENERIC_PRINTER = "generic_220"
DEFAULT_MATERIAL = "pla"


class UnknownProfile(KeyError):
    def __str__(self) -> str:
        return f"No printer or material called '{self.args[0]}'."


class BadProfile(ValueError):
    """A custom profile the user sent is not usable. The message says why."""


@lru_cache(maxsize=1)
def _builtin() -> tuple[dict[str, PrinterProfile], dict[str, MaterialProfile]]:
    p = json.loads((HERE / "printers.json").read_text())["printers"]
    m = json.loads((HERE / "materials.json").read_text())["materials"]
    printers = {x["id"]: PrinterProfile(**x) for x in p}
    materials = {x["id"]: MaterialProfile(**x) for x in m}
    if len(printers) != len(p) or len(materials) != len(m):
        raise RuntimeError("duplicate profile id in printers.json or materials.json")
    return printers, materials


def printers() -> list[PrinterProfile]:
    return list(_builtin()[0].values())


def materials() -> list[MaterialProfile]:
    return list(_builtin()[1].values())


def printer(profile_id: str, custom: dict[str, PrinterProfile] | None = None) -> PrinterProfile:
    found = (custom or {}).get(profile_id) or _builtin()[0].get(profile_id)
    if found is None:
        raise UnknownProfile(profile_id)
    return found


def material(profile_id: str, custom: dict[str, MaterialProfile] | None = None) -> MaterialProfile:
    found = (custom or {}).get(profile_id) or _builtin()[1].get(profile_id)
    if found is None:
        raise UnknownProfile(profile_id)
    return found


def _custom_id(given: Any, name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(given or name).lower()).strip("_")[:40] or "profile"
    return slug if slug.startswith("custom_") else f"custom_{slug}"


def _fill(model: type, base: Any, data: dict[str, Any], required: tuple[str, ...]) -> Any:
    missing = [k for k in required if data.get(k) in (None, "", [])]
    if missing:
        raise BadProfile(f"A custom profile needs: {', '.join(missing)}.")
    unknown = sorted(set(data) - set(model.model_fields) - {"custom", "filled_in"})
    if unknown:
        raise BadProfile(f"Unknown fields: {', '.join(unknown)}.")
    values = base.model_dump(exclude={"custom", "filled_in"})
    filled = [k for k in values if k not in ("id", "name") and data.get(k) is None]
    values.update({k: v for k, v in data.items() if v is not None and k not in ("custom", "filled_in")})
    values["id"] = _custom_id(data.get("id"), data["name"])
    try:
        return model(**values, custom=True, filled_in=sorted(filled))
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(x) for x in first["loc"]) or "profile"
        raise BadProfile(f"{where}: {first['msg']}") from exc


def make_custom_printer(data: dict[str, Any]) -> PrinterProfile:
    """A printer from the user. Only name and build volume are needed; the rest comes from the generic printer."""
    data = dict(data)
    if data.get("nozzles_mm") and not data.get("default_nozzle_mm"):
        data["default_nozzle_mm"] = 0.4 if 0.4 in data["nozzles_mm"] else data["nozzles_mm"][0]
    return _fill(PrinterProfile, printer(GENERIC_PRINTER), data, ("name", "build_mm"))


def make_custom_material(data: dict[str, Any]) -> MaterialProfile:
    """A material from the user. Missing values come from a built-in of the same filament type, or PLA."""
    kind = str(data.get("filament_type") or "").upper()
    base = next((m for m in materials() if m.filament_type == kind), material(DEFAULT_MATERIAL))
    data = {**data, "filament_type": kind or base.filament_type}
    return _fill(MaterialProfile, base, data, ("name",))


def compatibility_warnings(p: PrinterProfile, m: MaterialProfile, nozzle_mm: float | None = None) -> list[str]:
    """Plain-language problems with printing material `m` on printer `p`."""
    out = []
    if m.bed_c > p.max_bed_c:
        out.append(f"{m.name} needs a {m.bed_c:.0f} °C bed, but the {p.name} only reaches {p.max_bed_c:.0f} °C.")
    if m.needs_enclosure and not p.enclosed:
        out.append(f"{m.name} warps and cracks without an enclosure, and the {p.name} is open.")
    if m.abrasive and not p.hardened_nozzle:
        out.append(f"{m.name} wears out a standard nozzle. Fit a hardened nozzle on the {p.name} first.")
    if nozzle_mm is not None and nozzle_mm not in p.nozzles_mm:
        sizes = ", ".join(f"{n:g}" for n in p.nozzles_mm)
        out.append(f"The {p.name} takes {sizes} mm nozzles, not {nozzle_mm:g} mm.")
    return out
