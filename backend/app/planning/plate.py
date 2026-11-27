"""Several parts on one plate: each copy's footprint, arranging copies on the bed, and the plate checks.

Positions are offsets of a copy's footprint centre from the bed centre, in mm. A footprint is the rectangle the
part covers on the bed in its print position (its x and y extent after `placed`)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import trimesh

from ..geometry import placed
from ..risks.context import new_risk
from ..schemas import Risk, RiskType, Severity

GAP_MM = 5.0
EPS = 0.01

Size = tuple[float, float]
Pos = tuple[float, float]


def footprint(mesh: trimesh.Trimesh, rotation: object) -> Size:
    """Width (x) and depth (y) the part covers on the bed in this rotation."""
    w, d, _ = placed(mesh, rotation).extents
    return float(w), float(d)


@dataclass(frozen=True)
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    @classmethod
    def at(cls, pos: Pos, size: Size) -> "Rect":
        return cls(pos[0] - size[0] / 2, pos[1] - size[1] / 2, pos[0] + size[0] / 2, pos[1] + size[1] / 2)

    def hits(self, other: "Rect", margin: float = 0.0) -> bool:
        """True when the rectangles overlap by more than EPS, with `other` grown by `margin` on every side."""
        return (self.x0 < other.x1 + margin - EPS and other.x0 - margin < self.x1 - EPS
                and self.y0 < other.y1 + margin - EPS and other.y0 - margin < self.y1 - EPS)


def arrange(sizes: list[Size], positions: list[list[Pos]], pinned: list[list[bool]], bed: Size,
            gap: float = GAP_MM) -> list[list[Pos]]:
    """New positions for every copy. Pinned copies keep their spot; the others are packed in shelves (rows),
    largest first, `gap` apart and clear of the pinned ones. Copies that do not fit go past the back of the bed
    (the plate check then reports them). With nothing pinned, the group is centred on the bed."""
    bx, by = bed
    out = [list(p) for p in positions]
    obstacles = [Rect.at(positions[i][k], sizes[i]) for i in range(len(sizes))
                 for k in range(len(positions[i])) if pinned[i][k]]
    items = sorted(((i, k) for i in range(len(sizes)) for k in range(len(positions[i])) if not pinned[i][k]),
                   key=lambda ik: (-sizes[ik[0]][0] * sizes[ik[0]][1], ik))
    if not items:
        return out
    # Pack in corner coordinates (0..bx, 0..by), then move to centre offsets.
    corner = [Rect(r.x0 + bx / 2, r.y0 + by / 2, r.x1 + bx / 2, r.y1 + by / 2) for r in obstacles]
    x = y = shelf = 0.0
    spots: dict[tuple[int, int], Rect] = {}
    for i, k in items:
        w, d = sizes[i]
        while True:
            if x > 0 and x + w > bx + EPS:
                y += (shelf or gap) + (gap if shelf else 0.0)
                x, shelf = 0.0, 0.0
            r = Rect(x, y, x + w, y + d)
            hit = next((o for o in corner if r.hits(o, gap)), None)
            if hit is None:
                break
            x = hit.x1 + gap
        spots[(i, k)] = r
        shelf = max(shelf, d)
        x += w + gap
    dx = dy = 0.0
    if not obstacles:
        lo_x = min(r.x0 for r in spots.values())
        hi_x = max(r.x1 for r in spots.values())
        lo_y = min(r.y0 for r in spots.values())
        hi_y = max(r.y1 for r in spots.values())
        dx = (bx - (hi_x - lo_x)) / 2 - lo_x if hi_x - lo_x <= bx + EPS else -lo_x
        dy = (by - (hi_y - lo_y)) / 2 - lo_y if hi_y - lo_y <= by + EPS else -lo_y
    for (i, k), r in spots.items():
        out[i][k] = (round((r.x0 + r.x1) / 2 + dx - bx / 2, 3), round((r.y0 + r.y1) / 2 + dy - by / 2, 3))
    return out


@dataclass
class PlatePart:
    part_id: str
    name: str
    size: Size
    positions: list[Pos]


def plate_checks(parts: list[PlatePart], bed: Size) -> list[Risk]:
    """Critical risks for copies that overlap or reach off the bed. A part too big for the bed on its own is
    left to the size check."""
    bx, by = bed
    edge = Rect(-bx / 2, -by / 2, bx / 2, by / 2)
    found: list[Risk] = []
    for p in parts:
        if p.size[0] > bx + EPS or p.size[1] > by + EPS:
            continue
        off = []
        for k, pos in enumerate(p.positions):
            r = Rect.at(pos, p.size)
            past = max(edge.x0 - r.x0, r.x1 - edge.x1, edge.y0 - r.y0, r.y1 - edge.y1)
            if past > EPS:
                off.append((k, past))
        if off:
            n = len(off)
            which = "A copy" if n == 1 and len(p.positions) > 1 else "It" if len(p.positions) == 1 else f"{n} copies"
            first = p.positions[off[0][0]]
            found.append(new_risk(
                RiskType.plate_outside, Severity.critical,
                f"{p.name}: off the bed" if len(p.positions) == 1 else f"{p.name}: {n} {'copy' if n == 1 else 'copies'} off the bed",
                f"{which} reaches past the edge of the {bx:.0f} x {by:.0f} mm bed, by up to "
                f"{max(v for _, v in off):.0f} mm. The printer cannot print there.",
                "Drag it back onto the bed, choose Arrange, or print fewer copies at once.",
                location=(round(first[0], 2), round(first[1], 2), 0.0),
                part=p.part_id, copies_off=n, worst_mm=max(v for _, v in off)))

    # Overlaps: compare every pair of copies at once.
    owners, rects = [], []
    for pi, p in enumerate(parts):
        for k, pos in enumerate(p.positions):
            owners.append((pi, k))
            rects.append(Rect.at(pos, p.size))
    if len(rects) < 2:
        return found
    a = np.array([[r.x0, r.y0, r.x1, r.y1] for r in rects])
    ox = np.minimum(a[:, None, 2], a[None, :, 2]) - np.maximum(a[:, None, 0], a[None, :, 0])
    oy = np.minimum(a[:, None, 3], a[None, :, 3]) - np.maximum(a[:, None, 1], a[None, :, 1])
    hit = (ox > EPS) & (oy > EPS)
    pairs: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    for u, v in zip(*np.nonzero(np.triu(hit, k=1))):
        pa, pb = owners[u][0], owners[v][0]
        pairs[(min(pa, pb), max(pa, pb))].append((int(u), int(v)))
    for (pa, pb), hits in sorted(pairs.items()):
        u, v = hits[0]
        cx = (max(a[u, 0], a[v, 0]) + min(a[u, 2], a[v, 2])) / 2
        cy = (max(a[u, 1], a[v, 1]) + min(a[u, 3], a[v, 3])) / 2
        same = pa == pb
        title = f"{parts[pa].name}: copies overlap" if same else f"{parts[pa].name} and {parts[pb].name} overlap"
        who = f"copies of {parts[pa].name}" if same else f"{parts[pa].name} and {parts[pb].name}"
        found.append(new_risk(
            RiskType.plate_overlap, Severity.critical, title,
            f"The outlines of {who} overlap on the bed ({len(hits)} {'place' if len(hits) == 1 else 'places'}). "
            "The nozzle would print one into the other.",
            "Drag them apart, or choose Arrange to space every copy 5 mm apart.",
            location=(round(float(cx), 2), round(float(cy), 2), 0.0),
            part=parts[pa].part_id, other_part=parts[pb].part_id, overlaps=len(hits)))
    return found
