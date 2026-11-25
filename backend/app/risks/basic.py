"""Checks that look at the part as a whole: size, units, mesh quality."""
from __future__ import annotations

import numpy as np

from ..schemas import Confidence, Risk, RiskType, Severity, Units
from .context import CheckContext, new_risk

AXES = "xyz"


def check_build_volume(ctx: CheckContext) -> list[Risk]:
    size = np.asarray(ctx.mesh.extents, dtype=float)
    bed = np.asarray(ctx.setup.bed_mm, dtype=float)
    over = [i for i in range(3) if size[i] > bed[i] + 1e-6]
    if not over:
        return []
    parts = ", ".join(f"{AXES[i]} {size[i]:.0f} mm (printer: {bed[i]:.0f} mm)" for i in over)
    return [new_risk(
        RiskType.build_volume, Severity.critical, "Too big for the printer",
        f"In this position the part is larger than the print area: {parts}. The slicer will refuse it.",
        "Turn the part so it fits, scale it down, split it into pieces, or choose a printer with a bigger bed.",
        location=tuple(round(float(v), 2) for v in ctx.mesh.bounds.mean(axis=0)),
        **{f"size_{AXES[i]}_mm": float(size[i]) for i in range(3)},
        **{f"bed_{AXES[i]}_mm": float(bed[i]) for i in range(3)},
    )]


def check_units(ctx: CheckContext) -> list[Risk]:
    g = ctx.units_guess
    if g is None or (g.unit == Units.mm and g.confidence != Confidence.low):
        return []
    size = np.asarray(ctx.mesh.extents) * g.scale_to_mm
    if g.unit == Units.mm:
        suggestion = "Check the size against your design. If it is wrong, scale the model before printing."
    else:
        suggestion = (f"If it was designed in {'inches' if g.unit == Units.inch else 'metres'}, scale it by "
                      f"{g.scale_to_mm:g} to get {size[0]:.0f} x {size[1]:.0f} x {size[2]:.0f} mm.")
    return [new_risk(
        RiskType.units, Severity.warning, "The size looks wrong", g.reason, suggestion,
        unit_guess=g.unit.value, scale_to_mm=g.scale_to_mm, confidence=g.confidence.value,
    )]


def check_mesh_errors(ctx: CheckContext) -> list[Risk]:
    report = ctx.repair_report
    watertight = report.watertight if report is not None else bool(ctx.mesh.is_watertight)
    if watertight:
        return []
    return [new_risk(
        RiskType.mesh_errors, Severity.warning, "The model has holes",
        "The surface is not closed after repair, so the slicer has to guess where the inside is. It may fill "
        "gaps wrongly or leave parts out, and the volume shown is only approximate.",
        "Close the gaps in your CAD tool and export again, or run it through a mesh repair tool.",
    )]
