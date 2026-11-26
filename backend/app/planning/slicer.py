"""Slice a placed part with PrusaSlicer (headless) and estimate time, filament and cost."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import trimesh

from ..geometry import placed
from ..geometry.simplify import simplified
from ..schemas import Adhesion, Estimate, MaterialProfile, PrinterProfile, PrintSettings, SupportMode
from .toolpath import Toolpath, read_toolpath

log = logging.getLogger(__name__)

SLICER = os.environ.get("PRUSA_SLICER", "prusa-slicer")
TIMEOUT_S = float(os.environ.get("SLICER_TIMEOUT_S", "300"))
BRIM_MM = 5
RAFT_LAYERS = 3
GCODE_NAME = "part.gcode"


def slicer_config(p: PrinterProfile, m: MaterialProfile, s: PrintSettings) -> dict[str, str]:
    """PrusaSlicer options for this printer, material and settings."""
    bx, by, bz = p.build_mm
    speed = p.typical_speed_mm_s
    first = min(max(s.layer_mm, 0.2), 0.75 * s.nozzle_mm)
    angle = s.support_angle_deg or m.overhang_limit_deg
    acc = f"{p.max_accel_mm_s2:g},{p.max_accel_mm_s2:g}"
    feed = f"{p.max_speed_mm_s:g},{p.max_speed_mm_s:g}"
    return {
        "printer_technology": "FFF",
        "gcode_flavor": "marlin2",
        "use_relative_e_distances": "1",
        "layer_gcode": "G92 E0",  # PrusaSlicer requires this with relative extrusion
        "arc_fitting": "disabled",
        "bed_shape": f"0x0,{bx:g}x0,{bx:g}x{by:g},0x{by:g}",
        "max_print_height": f"{bz:g}",
        "nozzle_diameter": f"{s.nozzle_mm:g}",
        "layer_height": f"{s.layer_mm:g}",
        "first_layer_height": f"{first:g}",
        "perimeters": str(s.walls),
        "top_solid_layers": str(s.top_layers),
        "bottom_solid_layers": str(s.bottom_layers),
        "fill_density": f"{s.infill_percent}%",
        "fill_pattern": s.infill_pattern,
        "support_material": "0" if s.supports == SupportMode.off else "1",
        "support_material_auto": "1",
        "support_material_buildplate_only": "1" if s.supports == SupportMode.bed_only else "0",
        "support_material_threshold": f"{round(90 - angle):d}",  # PrusaSlicer measures from horizontal
        "skirts": "1" if s.adhesion == Adhesion.skirt else "0",
        "brim_width": f"{BRIM_MM if s.adhesion == Adhesion.brim else 0}",
        "raft_layers": f"{RAFT_LAYERS if s.adhesion == Adhesion.raft else 0}",
        "filament_diameter": "1.75",
        "filament_density": f"{m.density_g_cm3:g}",
        "filament_type": m.filament_type,
        "filament_cost": f"{m.price_per_kg:g}",
        "filament_max_volumetric_speed": f"{m.max_flow_mm3_s:g}",
        "temperature": f"{m.nozzle_c:g}",
        "first_layer_temperature": f"{m.nozzle_c:g}",
        "bed_temperature": f"{m.bed_c:g}",
        "first_layer_bed_temperature": f"{m.bed_c:g}",
        "cooling": "1" if m.fan_percent else "0",
        "fan_always_on": "1" if m.fan_percent else "0",
        "min_fan_speed": str(m.fan_percent),
        "max_fan_speed": str(m.fan_percent),
        "perimeter_speed": f"{speed * 0.8:.0f}",
        "external_perimeter_speed": f"{speed * 0.5:.0f}",
        "infill_speed": f"{speed:.0f}",
        "solid_infill_speed": f"{speed * 0.8:.0f}",
        "top_solid_infill_speed": f"{speed * 0.5:.0f}",
        "support_material_speed": f"{speed * 0.8:.0f}",
        "bridge_speed": f"{min(speed * 0.5, 50):.0f}",
        "gap_fill_speed": f"{speed * 0.5:.0f}",
        "travel_speed": f"{min(speed * 2, p.max_speed_mm_s):.0f}",
        "first_layer_speed": "30",
        "machine_limits_usage": "time_estimate_only",
        "machine_max_feedrate_x": feed,
        "machine_max_feedrate_y": feed,
        "machine_max_acceleration_extruding": acc,
        "machine_max_acceleration_x": acc,
        "machine_max_acceleration_y": acc,
        "machine_max_acceleration_travel": acc,
    }


def slice_part(mesh: trimesh.Trimesh, p: PrinterProfile, m: MaterialProfile, s: PrintSettings, out_dir: Path,
               settings_hash: str = "", currency: str = "USD",
               timeout_s: float | None = None) -> tuple[Estimate, Toolpath | None]:
    """Slice `mesh` (the stored mesh) in the orientation in `s`. Keeps the G-code in `out_dir`."""
    part = placed(mesh, s.rotation)
    lite, was_simplified = simplified(part)
    out_dir.mkdir(parents=True, exist_ok=True)
    gcode = out_dir / GCODE_NAME
    gcode.unlink(missing_ok=True)

    def rough(reason: str) -> tuple[Estimate, None]:
        log.info("rough estimate: %s", reason)
        return rough_estimate(part, p, m, s, reason, settings_hash, currency), None

    if shutil.which(SLICER) is None and not Path(SLICER).exists():
        return rough("PrusaSlicer is not installed on this server.")
    with tempfile.TemporaryDirectory(prefix="slice-") as tmp:
        tmp_path = Path(tmp)
        stl = tmp_path / "part.stl"
        lite.export(stl)
        cfg = tmp_path / "config.ini"
        cfg.write_text("".join(f"{k} = {v}\n" for k, v in slicer_config(p, m, s).items()))
        (tmp_path / "datadir").mkdir()
        cmd = [SLICER, "--export-gcode", "--load", str(cfg), "--datadir", str(tmp_path / "datadir"),
               "--center", f"{p.build_mm[0] / 2:g},{p.build_mm[1] / 2:g}", "--output", str(gcode), str(stl)]
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, cwd=tmp,
                                  timeout=TIMEOUT_S if timeout_s is None else timeout_s)
        except subprocess.TimeoutExpired:
            gcode.unlink(missing_ok=True)
            return rough(f"PrusaSlicer took longer than {TIMEOUT_S if timeout_s is None else timeout_s:.0f} s.")
        except OSError as exc:
            return rough(f"PrusaSlicer could not start ({exc.strerror or type(exc).__name__}).")
        if done.returncode != 0 or not gcode.exists():
            detail = (done.stderr or done.stdout or "").strip().splitlines()
            last = detail[-1][:200] if detail else f"exit code {done.returncode}"
            log.warning("PrusaSlicer failed: %s", last)
            return rough(f"PrusaSlicer could not slice this part: {last}")

    raft = RAFT_LAYERS if s.adhesion == Adhesion.raft else 0
    path = read_toolpath(gcode, m.density_g_cm3, raft_layers=raft)
    path.settings_hash = settings_hash
    if "time_s" not in path.totals or "filament_g" not in path.totals:
        return rough("PrusaSlicer did not report a time and filament total.")

    total_g = path.totals["filament_g"]
    counted = path.total_grams or 1.0
    scale = total_g / counted
    support_g = (path.grams.get("support", 0) + path.grams.get("support_interface", 0)) * scale
    adhesion_g = path.grams.get("skirt_brim", 0) * scale
    estimate = Estimate(
        source="slicer", time_s=round(path.totals["time_s"], 1),
        filament_mm=round(path.totals.get("filament_mm", 0.0), 1), filament_g=round(total_g, 2),
        part_g=round(max(total_g - support_g - adhesion_g, 0.0), 2), support_g=round(support_g, 2),
        adhesion_g=round(adhesion_g, 2), cost=round(total_g / 1000 * m.price_per_kg, 2), currency=currency,
        simplified=was_simplified, settings_hash=settings_hash, gcode_available=True,
    )
    return estimate, path


def rough_estimate(part: trimesh.Trimesh, p: PrinterProfile, m: MaterialProfile, s: PrintSettings, reason: str,
                   settings_hash: str = "", currency: str = "USD") -> Estimate:
    """A labelled guess from volume and settings, for when the slicer cannot run."""
    volume = abs(float(part.volume)) if part.is_watertight else float(part.convex_hull.volume)
    shell = min(volume, float(part.area) * s.walls * s.nozzle_mm)
    plastic = shell + (volume - shell) * s.infill_percent / 100
    grams = plastic * m.density_g_cm3 / 1000
    flow = min(m.max_flow_mm3_s, p.typical_speed_mm_s * s.nozzle_mm * s.layer_mm)
    seconds = plastic / flow * 1.5 if flow > 0 else 0.0
    length = plastic / (np.pi * (1.75 / 2) ** 2)
    return Estimate(
        source="rough", rough_reason=f"{reason} This is a rough estimate from the part's volume.",
        time_s=round(seconds, 1), filament_mm=round(length, 1), filament_g=round(grams, 2), part_g=round(grams, 2),
        support_g=0.0, adhesion_g=0.0, cost=round(grams / 1000 * m.price_per_kg, 2), currency=currency,
        note="A rough estimate from the part's volume, not a slice. Real numbers can differ a lot.",
        settings_hash=settings_hash, gcode_available=False,
    )
