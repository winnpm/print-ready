"""Every settings recommendation, as one table. The first matching rule for a setting wins.

A rule's reason is a template filled from the facts and the value, so each reason names what it is based on.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..schemas import Adhesion, MaterialProfile, PrinterProfile, RiskReport, RiskType, Severity, SupportMode


@dataclass
class Facts:
    printer: PrinterProfile
    material: MaterialProfile
    use: str | None = None
    environment: str | None = None
    priorities: set[str] = field(default_factory=set)
    flexible: bool = False
    support_areas: int = 0         # overhangs and long or unsupported bridges
    thinnest_mm: float | None = None
    thin_critical: bool = False
    no_contact: bool = False
    small_contact: bool = False
    slender: bool = False
    warping: bool = False

    @property
    def nozzle(self) -> float:
        if self.thin_critical and self.thinnest_mm is not None:
            fitting = [n for n in self.printer.nozzles_mm if n <= self.thinnest_mm]
            if fitting:
                return max(fitting)
        return self.printer.default_nozzle_mm

    @classmethod
    def from_report(cls, report: RiskReport | None, **kw: Any) -> "Facts":
        facts = cls(**kw)
        for r in report.risks if report else []:
            serious = r.severity in (Severity.critical, Severity.warning)
            held = bool(r.metrics.get("held_by_supports"))  # needs support, and supports are already on
            if r.type == RiskType.overhang and (serious or held):
                facts.support_areas += 1
            elif r.type == RiskType.bridge and (r.severity == Severity.warning or held):
                facts.support_areas += 1
            elif r.type == RiskType.thin_wall:
                t = r.metrics.get("thinnest_mm")
                if isinstance(t, (int, float)):
                    facts.thinnest_mm = t if facts.thinnest_mm is None else min(facts.thinnest_mm, t)
                facts.thin_critical |= r.severity == Severity.critical
            elif r.type == RiskType.bed_adhesion:
                facts.no_contact |= r.severity == Severity.critical
                facts.small_contact |= r.severity == Severity.warning
            elif r.type == RiskType.tipping and serious:
                facts.slender = True
            elif r.type == RiskType.warping and r.severity == Severity.warning:
                facts.warping = True
        return facts


def _layer(f: Facts, share: float) -> float:
    return round(round(f.nozzle * share / 0.02) * 0.02, 2)


@dataclass(frozen=True)
class Rule:
    id: str
    setting: str
    when: Callable[[Facts], bool]
    value: Callable[[Facts], Any]
    reason: str  # formatted with f (the facts) and v (the value)


def _always(f: Facts) -> bool:
    return True


RULES: list[Rule] = [
    # ------------------------------------------------------------- nozzle ---
    Rule("nozzle-thin", "nozzle_mm", lambda f: f.nozzle != f.printer.default_nozzle_mm, lambda f: f.nozzle,
         "The thinnest wall is {f.thinnest_mm:.2f} mm, too thin for the standard {f.printer.default_nozzle_mm:g} mm "
         "nozzle, so a {v:g} mm nozzle is needed to print it."),
    Rule("nozzle-default", "nozzle_mm", _always, lambda f: f.printer.default_nozzle_mm,
         "The {f.printer.name} comes with a {v:g} mm nozzle, the usual choice for most parts."),
    # ------------------------------------------------------------- layers ---
    Rule("layer-looks", "layer_mm", lambda f: "looks" in f.priorities, lambda f: _layer(f, 0.3),
         "You asked for good looks: {v:g} mm layers make the steps on curves and slopes much less visible."),
    Rule("layer-speed", "layer_mm", lambda f: "speed" in f.priorities, lambda f: _layer(f, 0.7),
         "You asked for speed: {v:g} mm layers mean fewer layers, so the print finishes sooner."),
    Rule("layer-default", "layer_mm", _always, lambda f: _layer(f, 0.5),
         "{v:g} mm is the usual balance of speed and finish for a {f.nozzle:g} mm nozzle."),
    # ------------------------------------------------------------- infill ---
    Rule("infill-load", "infill_percent", lambda f: f.use == "load_bearing", lambda f: 40,
         "It carries load, so {v}% infill makes the inside strong enough to share the work with the walls."),
    Rule("infill-strength", "infill_percent", lambda f: "strength" in f.priorities, lambda f: 30,
         "You asked for strength: {v}% infill is noticeably stiffer than the usual 15%."),
    Rule("infill-light", "infill_percent",
         lambda f: f.use == "decorative" or "save_material" in f.priorities, lambda f: 10,
         "It mostly has to hold its shape, so {v}% infill saves plastic and time."),
    Rule("infill-everyday", "infill_percent", lambda f: f.use == "everyday", lambda f: 20,
         "An everyday part gets knocked about, so {v}% infill gives it some extra toughness."),
    Rule("infill-default", "infill_percent", _always, lambda f: 15,
         "{v}% infill is enough for most parts that do not carry load."),
    Rule("pattern-lightning", "infill_pattern",
         lambda f: f.use == "decorative" or ("save_material" in f.priorities and f.use != "load_bearing"),
         lambda f: "lightning",
         "Lightning infill only builds what the top surfaces need to rest on, so it uses the least plastic."),
    Rule("pattern-gyroid", "infill_pattern", _always, lambda f: "gyroid",
         "Gyroid is about equally strong in every direction, and the nozzle never drags across earlier lines."),
    # -------------------------------------------------------------- walls ---
    Rule("walls-load", "walls", lambda f: f.use == "load_bearing" or "strength" in f.priorities, lambda f: 4,
         "Most of a printed part's strength comes from its walls, so {v} walls for a part that has to be strong."),
    Rule("walls-outdoors", "walls", lambda f: f.environment == "outdoors", lambda f: 3,
         "Outdoors, a third wall keeps water out of the infill and the part stiffer in the heat."),
    Rule("walls-default", "walls", _always, lambda f: 2,
         "{v} walls are enough for a part that does not carry much load."),
    Rule("top-looks", "top_layers", lambda f: "looks" in f.priorities, lambda f: 6,
         "{v} top layers close the top surface completely, so no infill pattern shows through."),
    Rule("top-load", "top_layers", lambda f: f.use == "load_bearing", lambda f: 5,
         "{v} top layers make a thicker skin on a part that carries load."),
    Rule("top-default", "top_layers", _always, lambda f: 4,
         "{v} top layers cover the infill with a smooth surface."),
    Rule("bottom-load", "bottom_layers", lambda f: f.use == "load_bearing", lambda f: 4,
         "{v} bottom layers make a thicker base on a part that carries load."),
    Rule("bottom-default", "bottom_layers", _always, lambda f: 3,
         "{v} bottom layers give a solid, flat base."),
    # ----------------------------------------------------------- supports ---
    Rule("supports-needed", "supports", lambda f: f.support_areas > 0, lambda f: SupportMode.bed_only,
         "{f.support_areas} area(s) hang out further than {f.material.name} can print on its own. Supports from "
         "the bed only keep marks off the part's surfaces; switch to everywhere if the preview shows gaps."),
    Rule("supports-none", "supports", _always, lambda f: SupportMode.off,
         "Nothing hangs out further than {f.material.name} can print on its own, so no supports are needed."),
    Rule("support-angle", "support_angle_deg", _always, lambda f: f.material.overhang_limit_deg,
         "{f.material.name} prints overhangs up to about {v:g}° from vertical without help."),
    # ----------------------------------------------------------- adhesion ---
    Rule("adhesion-raft", "adhesion", lambda f: f.no_contact, lambda f: Adhesion.raft,
         "The part touches the bed only at a point or edge, so a raft gives it a flat base to stand on."),
    Rule("adhesion-brim-contact", "adhesion", lambda f: f.small_contact, lambda f: Adhesion.brim,
         "Only a small area touches the bed, so a brim widens the first layer and holds it down."),
    Rule("adhesion-brim-slender", "adhesion", lambda f: f.slender, lambda f: Adhesion.brim,
         "The part is tall and narrow, so a brim steadies its base."),
    Rule("adhesion-brim-warp", "adhesion", lambda f: f.warping or f.material.warp_tendency == "high",
         lambda f: Adhesion.brim,
         "{f.material.name} shrinks as it cools and can lift at the corners, so a brim holds the edges down."),
    Rule("adhesion-skirt", "adhesion", _always, lambda f: Adhesion.skirt,
         "A skirt primes the nozzle before the part starts. The part needs no extra hold on the bed."),
]

SETTINGS = ("nozzle_mm", "layer_mm", "infill_percent", "infill_pattern", "walls", "top_layers", "bottom_layers",
            "supports", "support_angle_deg", "adhesion")


def apply_rules(facts: Facts) -> list[tuple[Rule, Any]]:
    """The winning rule and its value for every setting, in SETTINGS order."""
    out = []
    for setting in SETTINGS:
        rule = next(r for r in RULES if r.setting == setting and r.when(facts))
        out.append((rule, rule.value(facts)))
    return out


def describe(value: Any) -> str:
    if hasattr(value, "value"):
        return {"bed_only": "from the bed only"}.get(value.value, value.value)
    return f"{value:g}" if isinstance(value, float) else str(value)
