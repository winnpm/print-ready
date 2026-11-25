"""How the part sits on the bed: contact area, tipping, slender parts, warping."""
from __future__ import annotations

import numpy as np
import shapely

from ..schemas import Risk, RiskType, Severity
from .context import CheckContext, new_risk
from .regions import rectangle_sides

NO_CONTACT_MM2 = 0.01
SMALL_CONTACT_MM2 = 25.0
SMALL_CONTACT_SHARE = 0.05
SLENDER_RATIO = 6.0


def _lowest_faces(ctx: CheckContext) -> np.ndarray:
    low = float(ctx.mesh.bounds[0][2])
    return np.flatnonzero(ctx.mesh.triangles[:, :, 2].min(axis=1) <= low + ctx.setup.layer_mm)


def check_bed_adhesion(ctx: CheckContext) -> list[Risk]:
    area = float(ctx.footprint.area)
    if area < NO_CONTACT_MM2:
        faces = _lowest_faces(ctx)
        return [new_risk(
            RiskType.bed_adhesion, Severity.critical, "Touches the bed only at a point",
            "No flat face rests on the bed: the part meets it at a point or an edge. The first layer has "
            "nothing to stick to, so the print will come loose.",
            "Rotate the part so a flat face is down, cut a flat into the bottom, or print with supports and a raft.",
            faces=faces, contact_mm2=area,
        )]
    share = area / ctx.shadow_area if ctx.shadow_area > 0 else 1.0
    if area < SMALL_CONTACT_MM2 or share < SMALL_CONTACT_SHARE:
        return [new_risk(
            RiskType.bed_adhesion, Severity.warning, "Small contact with the bed",
            f"Only {area:.0f} mm² touches the bed, {share:.0%} of the part's outline seen from above. "
            "A small first layer can let go part-way through the print.",
            "Add a brim, or rotate the part so a larger face is down.",
            faces=ctx.footprint_faces, contact_mm2=area, contact_share=share,
        )]
    return []


def check_tipping(ctx: CheckContext) -> list[Risk]:
    hull = ctx.footprint_hull
    if hull.is_empty or hull.area < NO_CONTACT_MM2:
        return []  # no contact at all is reported by check_bed_adhesion
    com = ctx.centre_of_mass
    location = tuple(round(float(v), 2) for v in com)
    if not hull.buffer(0.01).contains(shapely.Point(com[0], com[1])):
        return [new_risk(
            RiskType.tipping, Severity.critical, "Will tip over",
            "The part's centre of weight is outside the area it stands on, so it will lean and fall as it "
            "gets taller.",
            "Rotate the part so it stands on a wider face, or add supports or a brim to hold it.",
            faces=ctx.footprint_faces, location=location,  # type: ignore[arg-type]
        )]
    narrow, _ = rectangle_sides(hull)
    height = float(ctx.mesh.extents[2])
    if narrow > 0 and height / narrow > SLENDER_RATIO:
        ratio = height / narrow
        return [new_risk(
            RiskType.tipping, Severity.warning, "Tall and thin: may wobble",
            f"The part is {height:.0f} mm tall but only {narrow:.1f} mm wide at the base, {ratio:.0f} times taller "
            "than wide. The nozzle can knock it or it can sway, and the top prints poorly.",
            "Lay it on its side if the shape allows, add a brim, or print several so each layer has time to cool.",
            faces=ctx.footprint_faces, location=location,  # type: ignore[arg-type]
            height_mm=height, base_width_mm=narrow, ratio=ratio,
        )]
    return []


def check_warping(ctx: CheckContext) -> list[Risk]:
    _, longest = rectangle_sides(ctx.footprint_hull)
    limit = ctx.setup.warp_limit_mm
    if longest <= limit / 2:
        return []
    warn = longest > limit
    return [new_risk(
        RiskType.warping, Severity.warning if warn else Severity.info,
        "Corners may lift" if warn else "Long base",
        f"The part's base is {longest:.0f} mm long. Plastic shrinks as it cools, and over long distances that "
        f"pulls the corners up off the bed (this material starts to suffer above about {limit:.0f} mm).",
        "Use a brim, a clean and warm bed, and an enclosure if you have one. Rounding sharp corners helps too."
        if warn else "Usually fine. Keep the bed clean and consider a brim.",
        faces=ctx.footprint_faces, base_length_mm=longest, limit_mm=limit,
    )]
