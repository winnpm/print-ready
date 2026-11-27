"""Print settings: the hash results are tied to, and the numbers the risk engine needs."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from ..risks import PrintSetup
from ..schemas import MaterialProfile, PrinterProfile, PrintSettings


def _canonical(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, dict):
        return {k: _canonical(v) for k, v in sorted(value.items())}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    return value


def settings_hash(settings: PrintSettings, model_key: str, extra: Any = None) -> str:
    """Stable 16-hex id of these settings on this model. `extra` covers anything else a result depends on
    (for example custom profile contents)."""
    payload = {"settings": settings.model_dump(mode="json"), "model": model_key, "extra": extra}
    text = json.dumps(_canonical(payload), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def print_setup(p: PrinterProfile, m: MaterialProfile, s: PrintSettings) -> PrintSetup:
    """What the risk checks need, from the chosen printer, material and settings."""
    return PrintSetup(
        bed_mm=tuple(float(v) for v in p.build_mm),  # type: ignore[arg-type]
        nozzle_mm=s.nozzle_mm,
        layer_mm=s.layer_mm,
        overhang_limit_deg=s.support_angle_deg or m.overhang_limit_deg,
        bridge_limit_mm=m.bridge_limit_mm,
        warp_tendency=m.warp_tendency,
        supports=s.supports.value,
    )
