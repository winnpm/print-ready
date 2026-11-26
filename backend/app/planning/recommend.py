"""Recommend settings for a part, with a reason for each, and rank materials for its use."""
from __future__ import annotations

from ..profiles import compatibility_warnings
from ..schemas import (MaterialFit, MaterialProfile, MeshStats, PartContext, PrinterProfile, PrintSettings,
                       Recommendation, RiskReport, SettingReason)
from .rules import Facts, apply_rules, describe

GOOD, OK = 70, 40
LONG_BASE_MM = 100


def rank_materials(context: PartContext, printer: PrinterProfile, materials: list[MaterialProfile],
                   base_mm: float = 0.0) -> list[MaterialFit]:
    """Every material scored 0-100 for this use on this printer, best first."""
    out = []
    for m in materials:
        penalties = _penalties(m, context, printer, base_mm)
        score = max(0, 100 - sum(p for p, _ in penalties))
        if penalties:
            reason = f"{m.name} {max(penalties)[1]}."
        else:
            reason = f"{m.name} suits this part" + (" and is easy to print." if m.ease >= 4 else ".")
        verdict = "good" if score >= GOOD else "ok" if score >= OK else "poor"
        out.append(MaterialFit(material_id=m.id, name=m.name, score=score, verdict=verdict, reason=reason,
                               custom=m.custom))
    out.sort(key=lambda x: (-x.score, x.name))
    return out


def _penalties(m: MaterialProfile, c: PartContext, p: PrinterProfile, base_mm: float) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    if c.environment == "hot":
        if m.softens_c < 80:
            out.append((60, f"softens at about {m.softens_c:.0f} °C, too low for a hot place such as a car"))
        elif m.softens_c < 100:
            out.append((25, f"softens at about {m.softens_c:.0f} °C, borderline for a hot place"))
    if c.environment == "outdoors" and not m.outdoor_ok:
        out.append((40, "fades or weakens in sunlight and weather"))
    if c.flexible and not m.flexible:
        out.append((70, "is rigid, and this part has to bend"))
    if not c.flexible and m.flexible:
        out.append((45, "is rubbery, and this part should be rigid"))
    if c.use == "load_bearing" and m.strength <= 2:
        out.append((40, "is not strong enough for a part that carries load"))
    elif c.use == "load_bearing" and m.strength == 3:
        out.append((10, "is only moderately strong for a part that carries load"))
    if m.ease < 5:
        out.append(((5 - m.ease) * 6, "is harder to print well than PLA" if m.ease < 4 else
                    "is a little fussier to print than PLA (stringing, slower cooling)"))
    if m.bed_c > p.max_bed_c:
        out.append((80, f"needs a {m.bed_c:.0f} °C bed and the {p.name} reaches {p.max_bed_c:.0f} °C"))
    if m.needs_enclosure and not p.enclosed:
        out.append((40, f"needs an enclosure to print without cracking, and the {p.name} is open"))
    if m.abrasive and not p.hardened_nozzle:
        out.append((50, f"would wear out the {p.name}'s standard nozzle"))
    if m.warp_tendency == "high" and base_mm > LONG_BASE_MM:
        out.append((20, f"tends to lift at the corners on a base {base_mm:.0f} mm long"))
    return out


def recommend(report: RiskReport | None, stats: MeshStats | None, context: PartContext, printer: PrinterProfile,
              materials: list[MaterialProfile], current: PrintSettings, material_chosen: bool) -> Recommendation:
    """Settings for this part on this printer. A material the user chose is kept, with a warning if it fits poorly."""
    base = max(stats.size[0], stats.size[1]) if stats else 0.0
    ranking = rank_materials(context, printer, materials, base)
    by_id = {m.id: m for m in materials}
    chosen_id = current.material_id if material_chosen and current.material_id in by_id else ranking[0].material_id
    material = by_id[chosen_id]

    facts = Facts.from_report(report, printer=printer, material=material, use=context.use,
                              environment=context.environment, priorities=set(context.priorities),
                              flexible=context.flexible)
    reasons = [SettingReason(setting="material_id", value=material.name,
                             reason=_material_reason(material, ranking, material_chosen))]
    update: dict = {"printer_id": printer.id, "material_id": material.id}
    for rule, value in apply_rules(facts):
        update[rule.setting] = value
        reasons.append(SettingReason(setting=rule.setting, value=describe(value),
                                     reason=rule.reason.format(f=facts, v=value)))
    settings = current.model_copy(update=update)
    settings = PrintSettings.model_validate(settings.model_dump())  # re-run validation on the new values

    warnings = compatibility_warnings(printer, material, settings.nozzle_mm)
    fit = next(x for x in ranking if x.material_id == material.id)
    if material_chosen and fit.verdict == "poor":
        warnings.append(f"You chose {material.name}, which is a poor fit: {fit.reason} It is kept as you asked.")
    return Recommendation(settings=settings, reasons=reasons, materials=ranking, warnings=warnings)


def _material_reason(m: MaterialProfile, ranking: list[MaterialFit], chosen: bool) -> str:
    fit = next(x for x in ranking if x.material_id == m.id)
    if chosen:
        return f"You chose {m.name}. {fit.reason}"
    return f"Best match for this part ({fit.score}/100). {fit.reason}"
