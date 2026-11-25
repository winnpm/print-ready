"""Run every check on a placed part and collect one report."""
from __future__ import annotations

import logging
import os
import time
from collections import Counter
from collections.abc import Callable, Sequence

import trimesh

from ..geometry import placed
from ..schemas import RepairReport, Risk, RiskReport, Severity, UnitsGuess
from .basic import check_build_volume, check_mesh_errors, check_units
from .bodies import check_sealed_cavity, check_separate_pieces
from .context import CheckContext, PrintSetup
from .overhang import check_bridges, check_overhangs
from .stability import check_bed_adhesion, check_tipping, check_warping
from .thickness import check_thin_walls

log = logging.getLogger(__name__)

Check = Callable[[CheckContext], list[Risk]]

# Order matters only as a tie-breaker within a severity.
CHECKS: list[Check] = [
    check_build_volume,
    check_units,
    check_mesh_errors,
    check_separate_pieces,
    check_sealed_cavity,
    check_bed_adhesion,
    check_tipping,
    check_overhangs,
    check_bridges,
    check_thin_walls,
    check_warping,
]
ALWAYS_RUN = {check_build_volume, check_units, check_mesh_errors}
LABELS = {
    "check_build_volume": "size against the printer",
    "check_units": "units",
    "check_mesh_errors": "mesh holes",
    "check_separate_pieces": "separate pieces",
    "check_sealed_cavity": "sealed hollows",
    "check_bed_adhesion": "bed contact",
    "check_tipping": "tipping",
    "check_overhangs": "overhangs",
    "check_bridges": "bridges",
    "check_thin_walls": "wall thickness",
    "check_warping": "warping",
}
BUDGET_S = float(os.environ.get("RISK_BUDGET_S", "60"))
MAX_FACES_PER_RISK = 50_000
_ORDER = {Severity.critical: 0, Severity.warning: 1, Severity.info: 2}


def analyze(mesh: trimesh.Trimesh, rotation: object = None, setup: PrintSetup | None = None,
            units_guess: UnitsGuess | None = None, repair_report: RepairReport | None = None,
            settings_hash: str = "", checks: Sequence[Check] | None = None,
            budget_s: float | None = None) -> RiskReport:
    """Check `mesh` (the stored mesh) as it sits on the bed after `rotation`. Face indices refer to `mesh`."""
    ctx = CheckContext(placed(mesh, rotation), setup, units_guess, repair_report)
    budget = BUDGET_S if budget_s is None else budget_s
    start = time.monotonic()
    found: list[Risk] = []
    not_checked: list[str] = []
    for check in CHECKS if checks is None else checks:
        label = LABELS.get(check.__name__, check.__name__)
        if check not in ALWAYS_RUN and time.monotonic() - start > budget:
            not_checked.append(label)
            continue
        try:
            found.extend(check(ctx))
        except Exception:  # one broken check must never sink the scan
            log.exception("risk check %s failed", check.__name__)
            not_checked.append(label)

    counters: Counter[str] = Counter()
    for risk in found:
        counters[risk.type.value] += 1
        risk.id = f"{risk.type.value}-{counters[risk.type.value]}"
        if len(risk.face_indices) > MAX_FACES_PER_RISK:
            risk.metrics["total_faces"] = len(risk.face_indices)
            risk.face_indices = risk.face_indices[:MAX_FACES_PER_RISK]
    found.sort(key=lambda r: _ORDER[r.severity])  # stable: check order is kept within a severity
    return RiskReport(risks=found, summary=summarize(found, not_checked), settings_hash=settings_hash,
                      not_checked=not_checked)


def summarize(risks: list[Risk], not_checked: list[str] | None = None) -> str:
    counts = Counter(r.severity for r in risks)
    parts = []
    for severity, one, many in ((Severity.critical, "critical problem", "critical problems"),
                                (Severity.warning, "warning", "warnings"),
                                (Severity.info, "note", "notes")):
        n = counts.get(severity, 0)
        if n:
            parts.append(f"{n} {one if n == 1 else many}")
    text = ", ".join(parts) if parts else "No problems found"
    if not_checked:
        text += f". Not checked: {', '.join(not_checked)}"
    return text
