"""File-backed job store: one folder per job, versioned job.json, atomic writes, per-job locks."""
from __future__ import annotations

import hashlib
import io
import os
import secrets
import shutil
import struct
import tempfile
import threading
import time
from collections import OrderedDict, defaultdict
from collections.abc import Callable
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import cKDTree

from .geometry.simplify import LITE_FACES, simplified
from .jobs import Job, Part
from .schemas import RiskReport

MESH = "mesh.stl"
VIEW = "view.bin"
VIEW_MAP = "view-map.npy"
JOB = "job.json"
GCODE = "part.gcode"
TOOLPATH = "toolpath.bin"
UNDO_DIR = "undo"
PARTS_DIR = "parts"
RISK_CACHE = "risk-cache"
RISK_CACHE_SIZE = 64
MESH_CACHE = 8
COMPUTED = {"stale", "readiness", "undo_label"}  # derived on read, never stored


class NotFound(Exception):
    def __init__(self, what: str = "part"):
        super().__init__(f"That {what} does not exist, or it belongs to someone else.")


class Conflict(Exception):
    """The job changed since the caller read it, or something else is already running."""


def mesh_key(mesh: trimesh.Trimesh) -> str:
    h = hashlib.sha256()
    h.update(np.ascontiguousarray(mesh.vertices, dtype=np.float64).tobytes())
    h.update(np.ascontiguousarray(mesh.faces, dtype=np.int64).tobytes())
    return h.hexdigest()


def view_bytes(mesh: trimesh.Trimesh) -> bytes:
    """uint32 vertex count, uint32 face count, float32 positions, uint32 indices (little-endian)."""
    v = np.ascontiguousarray(mesh.vertices, dtype="<f4")
    f = np.ascontiguousarray(mesh.faces, dtype="<u4")
    return struct.pack("<II", len(v), len(f)) + v.tobytes() + f.tobytes()


def read_view_bytes(data: bytes) -> tuple[np.ndarray, np.ndarray]:
    nv, nf = struct.unpack("<II", data[:8])
    v = np.frombuffer(data, dtype="<f4", count=nv * 3, offset=8).reshape(nv, 3)
    f = np.frombuffer(data, dtype="<u4", count=nf * 3, offset=8 + nv * 12).reshape(nf, 3)
    return v, f


class Store:
    def __init__(self, root: Path):
        self.root = root / "jobs"
        self.root.mkdir(parents=True, exist_ok=True)
        self._locks: defaultdict[str, threading.RLock] = defaultdict(threading.RLock)
        self._locks_guard = threading.Lock()
        self._meshes: OrderedDict[tuple[str, str], trimesh.Trimesh] = OrderedDict()
        self._mesh_guard = threading.Lock()
        self._busy: set[str] = set()

    # --------------------------------------------------------------- paths ---
    @staticmethod
    def new_id() -> str:
        return secrets.token_hex(8)

    def dir(self, job_id: str) -> Path:
        if not job_id.isalnum():
            raise NotFound()
        return self.root / job_id

    def path(self, job_id: str, name: str) -> Path:
        return self.dir(job_id) / name

    def part_dir(self, job_id: str, part_id: str) -> Path:
        """p0 lives in the job's folder (so jobs from before parts load unchanged), others in parts/<id>/."""
        if part_id == "p0":
            return self.dir(job_id)
        if not part_id.isalnum():
            raise NotFound("part")
        return self.dir(job_id) / PARTS_DIR / part_id

    def lock(self, job_id: str) -> threading.RLock:
        with self._locks_guard:
            return self._locks[job_id]

    # ----------------------------------------------------------- job files ---
    def load(self, job_id: str) -> Job:
        try:
            return Job.model_validate_json(self.path(job_id, JOB).read_text())
        except FileNotFoundError:
            raise NotFound() from None

    def _write(self, job: Job) -> None:
        target = self.path(job.job_id, JOB)
        job.sync()
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".job-", suffix=".json")
        with os.fdopen(fd, "w") as fh:
            fh.write(job.model_dump_json(exclude=COMPUTED))
        os.replace(tmp, target)

    def create(self, job: Job, original_name: str, original: bytes, mesh: trimesh.Trimesh) -> Job:
        folder = self.dir(job.job_id)
        folder.mkdir(parents=True)
        (folder / original_name).write_bytes(original)
        self.write_mesh(job, mesh)
        job.version = 1
        self._write(job)
        return job

    def save(self, job: Job) -> Job:
        """Save `job` if nobody saved since it was read; raises Conflict otherwise."""
        with self.lock(job.job_id):
            current = self.load(job.job_id)
            if current.version != job.version:
                raise Conflict("This part was changed somewhere else. Reload it and try again.")
            job.version += 1
            job.updated = _now()
            self._write(job)
            return job

    def update(self, job_id: str, change: Callable[[Job], None]) -> Job:
        """Apply `change` to the newest saved version (used by slow steps, so other edits are kept)."""
        with self.lock(job_id):
            job = self.load(job_id)
            change(job)
            job.version += 1
            job.updated = _now()
            self._write(job)
            return job

    def delete(self, job_id: str) -> None:
        with self.lock(job_id):
            shutil.rmtree(self.dir(job_id), ignore_errors=True)
        with self._mesh_guard:
            for key in [k for k in self._meshes if k[0] == job_id]:
                del self._meshes[key]

    # -------------------------------------------------------------- meshes ---
    def write_mesh(self, job: Job, mesh: trimesh.Trimesh, part_id: str | None = None) -> None:
        """Store a part's mesh and its viewer copy (the selected part by default). Sets `model_key` and
        `view_simplified` on the part, and on the job's top-level fields when it is the selected part."""
        pid = job.selected if part_id is None else part_id
        folder = self.part_dir(job.job_id, pid)
        folder.mkdir(parents=True, exist_ok=True)
        buf = io.BytesIO()
        mesh.export(buf, file_type="stl")
        (folder / MESH).write_bytes(buf.getvalue())
        stored = _read_stl(buf.getvalue())
        key = mesh_key(stored)
        view, was_simplified = simplified(stored, LITE_FACES)
        (folder / VIEW).write_bytes(view_bytes(view))
        (folder / VIEW_MAP).unlink(missing_ok=True)
        if was_simplified:
            _, nearest = cKDTree(stored.triangles_center).query(view.triangles_center)
            np.save(folder / VIEW_MAP, nearest.astype(np.int64))
        if pid == job.selected:
            job.model_key, job.view_simplified = key, was_simplified
        for p in job.parts:
            if p.part_id == pid:
                p.model_key, p.view_simplified = key, was_simplified
        with self._mesh_guard:
            self._meshes[(job.job_id, key)] = stored

    def mesh(self, job: Job, part: Part | None = None) -> trimesh.Trimesh:
        """A part's stored mesh (the selected part by default), exactly as saved: its face order is the
        reference for every risk."""
        pid, model_key = (job.selected, job.model_key) if part is None else (part.part_id, part.model_key)
        key = (job.job_id, model_key)
        with self._mesh_guard:
            if key in self._meshes:
                self._meshes.move_to_end(key)
                return self._meshes[key]
        mesh = _read_stl((self.part_dir(job.job_id, pid) / MESH).read_bytes())
        with self._mesh_guard:
            self._meshes[key] = mesh
            while len(self._meshes) > MESH_CACHE:
                self._meshes.popitem(last=False)
        return mesh

    @staticmethod
    def read_mesh_file(path: Path) -> trimesh.Trimesh:
        return _read_stl(path.read_bytes())

    def view_map(self, job_id: str, part_id: str = "p0") -> np.ndarray | None:
        path = self.part_dir(job_id, part_id) / VIEW_MAP
        return np.load(path) if path.exists() else None

    # ---------------------------------------------------------- risk cache ---
    def cached_risks(self, job_id: str, key: str) -> RiskReport | None:
        """One part's risk report for a setup hash, so a plate change does not check every part again."""
        path = self.path(job_id, RISK_CACHE) / f"{key}.json"
        try:
            return RiskReport.model_validate_json(path.read_text())
        except (FileNotFoundError, ValueError):
            return None

    def cache_risks(self, job_id: str, key: str, report: RiskReport) -> None:
        folder = self.path(job_id, RISK_CACHE)
        folder.mkdir(exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".r-", suffix=".json")
        with os.fdopen(fd, "w") as fh:
            fh.write(report.model_dump_json())
        os.replace(tmp, folder / f"{key}.json")
        files = sorted(folder.glob("*.json"), key=lambda f: f.stat().st_mtime)
        for old in files[:-RISK_CACHE_SIZE]:
            old.unlink(missing_ok=True)

    # ---------------------------------------------------------------- busy ---
    def start(self, job_id: str, what: str) -> None:
        with self._locks_guard:
            if job_id in self._busy:
                raise Conflict(f"This part is already being {what}. Wait for it to finish.")
            self._busy.add(job_id)

    def finish(self, job_id: str) -> None:
        with self._locks_guard:
            self._busy.discard(job_id)


def _now() -> float:
    return time.time()


def _read_stl(data: bytes) -> trimesh.Trimesh:
    """STL stores each triangle with its own corners. Merging them (process=True) joins faces that share edges,
    which the risk checks need; trimesh keeps the face order, so face indices stay valid."""
    return trimesh.load(io.BytesIO(data), file_type="stl", process=True)
