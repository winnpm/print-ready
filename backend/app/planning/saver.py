"""Material saver: lighter settings that keep what the part needs.

Each rule proposes one change with a reason, within the limits for the part's use. A proposed change that would add
a critical or warning risk is dropped (the caller checks; see `services.material_saver`).
"""
from __future__ import annotations

from dataclasses import dataclass

from ..schemas import Adhesion, PartContext, PrintSettings, RiskReport, RiskType, Severity, SupportMode

MIN_WALLS = 2
MIN_TOP_LAYERS = 3
LOAD_MIN_WALLS = 3
LOAD_MIN_INFILL = 15
OUTDOOR_MIN_WALLS = 3
LEAN_SHARE = 0.03   # saving less than this: the settings are already lean


@dataclass(frozen=True)
class Proposal:
    setting: str
    value: object
    reason: str


def _calls_for_adhesion(report: RiskReport | None) -> bool:
    for r in report.risks if report else []:
        if r.severity in (Severity.critical, Severity.warning) and r.type in (
                RiskType.bed_adhesion, RiskType.warping, RiskType.tipping):
            return True
    return False


def proposals(s: PrintSettings, ctx: PartContext, report: RiskReport | None) -> list[Proposal]:
    load = ctx.use == "load_bearing"
    outdoors = ctx.environment == "outdoors"
    looks = "looks" in ctx.priorities
    out: list[Proposal] = []

    target = 5 if ctx.use == "decorative" else 8
    floor = LOAD_MIN_INFILL if load else 0
    infill = max(target, floor)
    if s.infill_percent > infill:
        why = ("it carries load, so infill stays at the 15% minimum" if load and infill == floor else
               "the walls carry most of the strength; the inside only has to hold up the top")
        out.append(Proposal("infill_percent", infill, f"Infill {s.infill_percent}% to {infill}%: {why}."))

    if not load and s.infill_pattern != "lightning":
        out.append(Proposal("infill_pattern", "lightning",
                            "Infill pattern to lightning: it only builds what the top surfaces need to rest on."))

    min_walls = max(MIN_WALLS, LOAD_MIN_WALLS if load else 0, OUTDOOR_MIN_WALLS if outdoors else 0)
    if s.walls > min_walls:
        out.append(Proposal("walls", min_walls, f"{s.walls} walls to {min_walls}: enough for "
                            + ("a part that carries load." if load else "an outdoor part." if outdoors
                               else "a part that does not carry load.")))

    top = max(MIN_TOP_LAYERS, 5 if looks else 4)
    if s.top_layers > top:
        out.append(Proposal("top_layers", top, f"{s.top_layers} top layers to {top}: still a closed, smooth top."))
    if s.bottom_layers > 3:
        out.append(Proposal("bottom_layers", 3, f"{s.bottom_layers} bottom layers to 3: still a solid base."))

    if s.adhesion in (Adhesion.brim, Adhesion.raft) and not _calls_for_adhesion(report):
        out.append(Proposal("adhesion", Adhesion.skirt,
                            f"{s.adhesion.value.capitalize()} to skirt: nothing in the check needs the extra hold."))

    if s.supports == SupportMode.everywhere:
        out.append(Proposal("supports", SupportMode.bed_only,
                            "Supports everywhere to from the bed only: less support plastic, and none resting on "
                            "the part."))
    return out


def worse(before: RiskReport, after: RiskReport) -> bool:
    """True when `after` has more critical or warning risks than `before`."""
    def count(report: RiskReport) -> tuple[int, int]:
        return (sum(r.severity == Severity.critical for r in report.risks),
                sum(r.severity == Severity.warning for r in report.risks))
    b, a = count(before), count(after)
    return a[0] > b[0] or (a[0] == b[0] and a[1] > b[1])
