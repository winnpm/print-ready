"""Checks on separate pieces of the mesh: loose parts and sealed cavities."""
from __future__ import annotations

import numpy as np

from ..schemas import Risk, RiskType, Severity
from .context import CheckContext, new_risk
from .regions import weighted_centre

TOUCH_GAP_MM = 0.1  # pieces whose boxes come this close are treated as resting on each other


def check_separate_pieces(ctx: CheckContext) -> list[Risk]:
    pieces = [i for i, c in enumerate(ctx.container_of) if c is None]
    if len(pieces) < 2:
        return []
    half_layer = ctx.setup.layer_mm / 2
    floating = []
    for i in pieces:
        lo, hi = ctx.bodies[i].bounds
        if lo[2] <= half_layer:
            continue
        rests_on_other = False
        for j in pieces:
            if j == i:
                continue
            olo, ohi = ctx.bodies[j].bounds
            if np.all(lo <= ohi + TOUCH_GAP_MM) and np.all(hi >= olo - TOUCH_GAP_MM):
                rests_on_other = True
                break
        if not rests_on_other:
            floating.append(i)

    if floating:
        faces = np.concatenate([ctx.body_faces[i] for i in floating])
        lowest = min(float(ctx.bodies[i].bounds[0][2]) for i in floating)
        return [new_risk(
            RiskType.separate_pieces, Severity.warning,
            f"{len(floating)} piece{'s' if len(floating) > 1 else ''} would print in mid-air",
            f"The model has {len(pieces)} separate pieces, and {len(floating)} of them touch neither the bed nor "
            f"another piece (the lowest starts {lowest:.1f} mm up). The printer cannot lay plastic on air.",
            "Join the pieces in your CAD tool, move them down onto the bed, or print them separately.",
            faces=faces, location=weighted_centre(ctx.mesh, faces),
            pieces=len(pieces), floating=len(floating), lowest_floating_z_mm=lowest,
        )]
    return [new_risk(
        RiskType.separate_pieces, Severity.info, f"{len(pieces)} separate pieces",
        f"The model is made of {len(pieces)} pieces that are not joined. They will print side by side "
        "and come off the bed as separate parts.",
        "That is fine if you meant it. If they should be one part, join them in your CAD tool.",
        pieces=len(pieces),
    )]


def check_sealed_cavity(ctx: CheckContext) -> list[Risk]:
    risks = []
    for i, container in enumerate(ctx.container_of):
        if container is None:
            continue
        faces = ctx.body_faces[i]
        volume = abs(float(ctx.bodies[i].volume))
        risks.append(new_risk(
            RiskType.sealed_cavity, Severity.warning, "Sealed hollow inside the part",
            f"There is a closed empty space of about {volume:.0f} mm³ inside. It will print hollow, and any "
            "support the slicer puts inside it can never be taken out.",
            "If you want it hollow, add a small drain or vent hole. If not, fill it in your CAD tool.",
            faces=faces, location=weighted_centre(ctx.mesh, faces), cavity_volume_mm3=volume,
        ))
    return risks
