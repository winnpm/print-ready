"""Read PrusaSlicer G-code into a layer-by-layer toolpath for the print preview."""
from __future__ import annotations

import json
import math
import struct
from array import array
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

KINDS = ("outer_wall", "inner_wall", "overhang_wall", "infill", "solid_infill", "top_surface", "bridge",
         "gap_fill", "skirt_brim", "support", "support_interface", "other")
_K = {k: i for i, k in enumerate(KINDS)}
PRUSA_TYPES = {
    "External perimeter": "outer_wall",
    "Perimeter": "inner_wall",
    "Overhang perimeter": "overhang_wall",
    "Internal infill": "infill",
    "Solid infill": "solid_infill",
    "Top solid infill": "top_surface",
    "Ironing": "top_surface",
    "Bridge infill": "bridge",
    "Gap fill": "gap_fill",
    "Skirt/Brim": "skirt_brim",
    "Skirt": "skirt_brim",
    "Brim": "skirt_brim",
    "Support material": "support",
    "Support material interface": "support_interface",
}
THINNABLE = (_K["infill"], _K["solid_infill"])
MAX_SEGMENTS = 3_000_000
FILAMENT_DIAMETER_MM = 1.75
MAGIC = b"PRTP"


@dataclass
class Toolpath:
    segments: np.ndarray                     # float32 (N, 4): x0, y0, x1, y1
    kind: np.ndarray                         # uint8 (N,)
    layer_z: np.ndarray                      # float32 (L,)
    layer_start: np.ndarray                  # uint32 (L,)
    grams: dict[str, float]                  # filament per kind
    time_s: dict[str, float]                 # approximate extrusion time per kind
    layer_time_s: list[list[float]]          # approximate, per layer and kind
    travel_s: float = 0.0
    thinned: bool = False
    settings_hash: str = ""
    totals: dict[str, float] = field(default_factory=dict)  # PrusaSlicer's own footer numbers

    @property
    def total_grams(self) -> float:
        return float(sum(self.grams.values()))

    def header(self) -> dict:
        return {
            "version": 1, "kinds": list(KINDS), "segments": int(len(self.kind)),
            "layers": {"z": [round(float(z), 4) for z in self.layer_z], "start": [int(s) for s in self.layer_start]},
            "grams": {k: round(v, 3) for k, v in self.grams.items()},
            "time_s": {k: round(v, 1) for k, v in self.time_s.items()},
            "layer_time_s": [[round(t, 2) for t in row] for row in self.layer_time_s],
            "travel_s": round(self.travel_s, 1), "times_are_approximate": True,
            "thinned": self.thinned, "settings_hash": self.settings_hash,
        }

    def to_bytes(self) -> bytes:
        """MAGIC, header length (uint32), JSON header, padding to 4 bytes, float32 segments, uint8 kinds."""
        head = json.dumps(self.header(), separators=(",", ":")).encode()
        pad = (-(len(MAGIC) + 4 + len(head))) % 4
        return b"".join([MAGIC, struct.pack("<I", len(head)), head, b" " * pad,
                         self.segments.astype("<f4").tobytes(), self.kind.astype(np.uint8).tobytes()])

    @classmethod
    def from_bytes(cls, data: bytes) -> "Toolpath":
        if data[:4] != MAGIC:
            raise ValueError("not a toolpath")
        (n_head,) = struct.unpack("<I", data[4:8])
        head = json.loads(data[8:8 + n_head])
        offset = 8 + n_head + ((-(8 + n_head)) % 4)
        n = head["segments"]
        segments = np.frombuffer(data, dtype="<f4", count=n * 4, offset=offset).reshape(n, 4)
        kind = np.frombuffer(data, dtype=np.uint8, count=n, offset=offset + n * 16)
        return cls(segments=segments, kind=kind, layer_z=np.asarray(head["layers"]["z"], np.float32),
                   layer_start=np.asarray(head["layers"]["start"], np.uint32), grams=head["grams"],
                   time_s=head["time_s"], layer_time_s=head["layer_time_s"], travel_s=head["travel_s"],
                   thinned=head["thinned"], settings_hash=head["settings_hash"])


def parse_duration(text: str) -> float:
    """'1d 2h 3m 4s' -> seconds."""
    units = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    total = 0.0
    for part in text.split():
        if part[-1] in units:
            try:
                total += float(part[:-1]) * units[part[-1]]
            except ValueError:
                pass
    return total


def read_toolpath(path: Path, density_g_cm3: float, raft_layers: int = 0,
                  max_segments: int = MAX_SEGMENTS) -> Toolpath:
    grams_per_mm = math.pi * (FILAMENT_DIAMETER_MM / 2) ** 2 * density_g_cm3 / 1000.0
    seg = array("f")
    kinds = array("B")
    layer_z: list[float] = []
    layer_start: list[int] = []
    layer_time: list[list[float]] = []
    e_by_kind = [0.0] * len(KINDS)
    time_by_kind = [0.0] * len(KINDS)
    travel = 0.0
    totals: dict[str, float] = {}

    x = y = 0.0
    e_abs = 0.0
    relative_e = True
    feed = 1800.0  # mm/min until the file sets one
    kind = _K["other"]
    support, support_top, adhesion = _K["support"], _K["support_interface"], _K["skirt_brim"]
    pending_layer = False
    row = [0.0] * len(KINDS)

    with open(path, "r", errors="replace") as fh:
        for line in fh:
            c = line[:1]
            if c == ";":
                if line.startswith(";TYPE:"):
                    kind = _K[PRUSA_TYPES.get(line[6:].strip(), "other")]
                elif line.startswith(";LAYER_CHANGE"):
                    pending_layer = True
                elif line.startswith(";Z:") and pending_layer:
                    pending_layer = False
                    layer_z.append(float(line[3:]))
                    layer_start.append(len(kinds))
                    row = [0.0] * len(KINDS)
                    layer_time.append(row)
                elif line.startswith("; estimated printing time (normal mode) ="):
                    totals["time_s"] = parse_duration(line.split("=", 1)[1])
                elif line.startswith("; filament used [mm] ="):
                    totals["filament_mm"] = _first_float(line)
                elif line.startswith("; filament used [g] ="):
                    totals["filament_g"] = _first_float(line)
                continue
            if c != "G" and c != "M":
                continue
            if line.startswith("G1 ") or line.startswith("G0 "):
                nx, ny, e = x, y, 0.0
                for word in line.split(";", 1)[0].split()[1:]:
                    letter = word[0]
                    if letter == "X":
                        nx = float(word[1:])
                    elif letter == "Y":
                        ny = float(word[1:])
                    elif letter == "E":
                        v = float(word[1:])
                        if relative_e:
                            e = v
                        else:
                            e, e_abs = v - e_abs, v
                    elif letter == "F":
                        feed = float(word[1:])
                length = math.hypot(nx - x, ny - y)
                seconds = length / (feed / 60.0) if feed > 0 else 0.0
                if e > 0 and length > 0:
                    k = kind
                    if raft_layers and (k == support or k == support_top) and len(layer_z) <= raft_layers:
                        k = adhesion  # PrusaSlicer tags raft layers as support
                    seg.extend((x, y, nx, ny))
                    kinds.append(k)
                    e_by_kind[k] += e
                    time_by_kind[k] += seconds
                    row[k] += seconds
                elif length > 0:
                    travel += seconds
                # A filament move with no travel is a retraction or the push back after one: they cancel out.
                x, y = nx, ny
            elif line.startswith("M83"):
                relative_e = True
            elif line.startswith("M82"):
                relative_e = False
            elif line.startswith("G92"):
                for word in line.split(";", 1)[0].split()[1:]:
                    if word[0] == "E":
                        e_abs = float(word[1:])

    segments = np.frombuffer(seg, dtype=np.float32).reshape(-1, 4) if len(seg) else np.zeros((0, 4), np.float32)
    kind_arr = np.frombuffer(kinds, dtype=np.uint8) if len(kinds) else np.zeros(0, np.uint8)
    starts = np.asarray(layer_start, dtype=np.int64)
    segments, kind_arr, starts, thinned = _thin(segments, kind_arr, starts, max_segments)
    return Toolpath(
        segments=segments, kind=kind_arr, layer_z=np.asarray(layer_z, np.float32),
        layer_start=starts.astype(np.uint32),
        grams={KINDS[i]: e_by_kind[i] * grams_per_mm for i in range(len(KINDS)) if e_by_kind[i] > 0},
        time_s={KINDS[i]: time_by_kind[i] for i in range(len(KINDS)) if time_by_kind[i] > 0},
        layer_time_s=layer_time, travel_s=travel, thinned=thinned, totals=totals,
    )


def _first_float(line: str) -> float:
    try:
        return float(line.split("=", 1)[1].split(",")[0])
    except (IndexError, ValueError):
        return 0.0


def _thin(segments: np.ndarray, kind: np.ndarray, starts: np.ndarray, limit: int):
    """Keep every k-th infill move, with the smallest k that brings the total under `limit`."""
    n = len(kind)
    if n <= limit:
        return segments, kind, starts, False
    infill = np.isin(kind, THINNABLE)
    n_infill = int(infill.sum())
    n_other = n - n_infill
    if n_other >= limit or n_infill == 0:
        keep = ~infill if n_other >= limit else np.ones(n, bool)
    else:
        k = math.ceil(n_infill / (limit - n_other))
        rank = np.cumsum(infill) - 1
        keep = ~infill | (rank % k == 0)
    kept_before = np.concatenate([[0], np.cumsum(keep)])
    return segments[keep], kind[keep], kept_before[starts], True
