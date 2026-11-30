"""Read a model file into one triangle mesh in millimetres."""
from __future__ import annotations

import io
import os
import re
import struct
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import PurePath

import numpy as np
import trimesh

from .errors import CorruptFile, EmptyModel, TooDetailed, TooLarge, UnsupportedFormat

# Canonical format names. ".stp" is an alias for "step".
SUPPORTED_FORMATS = ("stl", "3mf", "obj", "step")
_ALIASES = {"stl": "stl", "3mf": "3mf", "obj": "obj", "step": "step", "stp": "step"}

DEFAULT_MAX_BYTES = 100 * 1024 * 1024

# STEP tessellation quality: how far the mesh may stray from the true surface.
STEP_LINEAR_DEFLECTION_MM = 0.05
STEP_ANGULAR_DEFLECTION_RAD = 0.3

# A 3MF is zipped XML, about 80 bytes per triangle unzipped. Refuse archives that would unzip to more than this per
# allowed triangle before reading them (this also stops zip bombs).
UNZIPPED_BYTES_PER_TRIANGLE = 250


@dataclass
class LoadedModel:
    mesh: trimesh.Trimesh
    source_format: str
    units_known: bool  # True when the file states its units (STEP is read as mm)


def file_format(filename: str) -> str:
    """The canonical format for a file name, or raise UnsupportedFormat."""
    ext = PurePath(filename or "").suffix.lower().lstrip(".")
    fmt = _ALIASES.get(ext)
    if fmt is None:
        raise UnsupportedFormat(
            f"'{ext or filename}' files are not supported. Use STL, 3MF, OBJ or STEP (.step, .stp)."
        )
    return fmt


def too_detailed(count: int, limit: int, exact: bool = True) -> TooDetailed:
    has = f"has {count:,} triangles, and this server" if exact else "has more triangles than this server"
    return TooDetailed(
        f"This model {has} checks models of up to {limit:,} triangles. Simplify it (for example with Decimate in "
        "Blender, or your slicer's simplify tool) and upload it again.")


def load_model(filename: str, data: bytes, max_bytes: int = DEFAULT_MAX_BYTES,
               max_triangles: int | None = None) -> LoadedModel:
    """Read a model. `max_triangles` caps the detail: checked from the file before parsing where the format allows
    (binary and ASCII STL, OBJ, 3MF), and on the result for every format."""
    fmt = file_format(filename)
    if len(data) > max_bytes:
        raise TooLarge(
            f"This file is {len(data) / 1_048_576:.0f} MB. The limit is {max_bytes / 1_048_576:.0f} MB."
        )
    if not data:
        raise EmptyModel("The file is empty.")
    _check_content(fmt, data)
    if max_triangles:
        _check_detail(fmt, data, max_triangles)
    mesh = _read_step(data) if fmt == "step" else _read_mesh(fmt, data)
    if mesh is None or len(mesh.faces) == 0:
        raise EmptyModel("The file loaded but contains no surfaces to print.")
    if max_triangles and len(mesh.faces) > max_triangles:
        raise too_detailed(len(mesh.faces), max_triangles)
    return LoadedModel(mesh=mesh, source_format=fmt, units_known=(fmt == "step"))


# ---------------------------------------------------------------- sniffing ---

def _check_content(fmt: str, data: bytes) -> None:
    """Refuse a file whose bytes do not look like its extension says."""
    wrong = CorruptFile(f"This does not look like a valid {fmt.upper()} file. Re-export it from your CAD tool.")
    if fmt == "stl":
        if _is_binary_stl(data):
            return
        head = data[:2048].lstrip().lower()
        if head.startswith(b"solid") and b"facet" in data[:200_000].lower():
            return
        raise wrong
    if fmt == "3mf":
        if not zipfile.is_zipfile(io.BytesIO(data)):
            raise wrong
        return
    if fmt == "obj":
        if not re.search(rb"(?m)^\s*v\s", data[:2_000_000]):
            raise wrong
        return
    if fmt == "step":
        if b"ISO-10303-21" not in data[:512]:
            raise wrong


def _check_detail(fmt: str, data: bytes, limit: int) -> None:
    """Refuse a file with too many triangles before parsing it, where the count can be read cheaply."""
    if fmt == "stl":
        count = struct.unpack("<I", data[80:84])[0] if _is_binary_stl(data) else data.count(b"endfacet")
        if count > limit:
            raise too_detailed(count, limit)
    elif fmt == "obj":
        count = len(re.findall(rb"(?m)^\s*f\s", data))  # each face is at least one triangle
        if count > limit:
            raise too_detailed(count, limit, exact=False)
    elif fmt == "3mf":
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            unzipped = sum(i.file_size for i in zf.infolist())
        if unzipped > limit * UNZIPPED_BYTES_PER_TRIANGLE:
            raise too_detailed(0, limit, exact=False)


def _is_binary_stl(data: bytes) -> bool:
    if len(data) < 84:
        return False
    (count,) = struct.unpack("<I", data[80:84])
    return len(data) == 84 + 50 * count


# ----------------------------------------------------------------- readers ---

def _read_mesh(fmt: str, data: bytes) -> trimesh.Trimesh:
    try:
        loaded = trimesh.load(io.BytesIO(data), file_type=fmt, force="mesh", process=True)
    except Exception as exc:  # trimesh raises many unrelated types on bad input
        raise CorruptFile(f"The {fmt.upper()} file could not be read ({type(exc).__name__}).") from exc
    if not isinstance(loaded, trimesh.Trimesh):
        raise CorruptFile(f"The {fmt.upper()} file has no triangle mesh in it.")
    return loaded


def _read_step(data: bytes) -> trimesh.Trimesh:
    """Tessellate a STEP file with OpenCascade. Units come out in mm."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    fd, path = tempfile.mkstemp(suffix=".step")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        reader = STEPControl_Reader()
        if reader.ReadFile(path) != IFSelect_RetDone:
            raise CorruptFile("The STEP file could not be read. Re-export it from your CAD tool.")
        if reader.TransferRoots() == 0:
            raise EmptyModel("The STEP file has no solids or surfaces to print.")
        shape = reader.OneShape()
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass

    BRepMesh_IncrementalMesh(shape, STEP_LINEAR_DEFLECTION_MM, False, STEP_ANGULAR_DEFLECTION_RAD, True)

    vertices: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        face = TopoDS.Face_s(explorer.Current())
        location = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, location)
        if tri is not None:
            move = location.Transformation()
            base = len(vertices)
            for i in range(1, tri.NbNodes() + 1):
                p = tri.Node(i).Transformed(move)
                vertices.append((p.X(), p.Y(), p.Z()))
            flip = face.Orientation() == TopAbs_REVERSED
            for i in range(1, tri.NbTriangles() + 1):
                a, b, c = tri.Triangle(i).Get()
                if flip:
                    b, c = c, b
                faces.append((base + a - 1, base + b - 1, base + c - 1))
        explorer.Next()

    if not faces:
        raise EmptyModel("The STEP file has no surfaces to print.")
    return trimesh.Trimesh(vertices=np.asarray(vertices), faces=np.asarray(faces), process=True)
