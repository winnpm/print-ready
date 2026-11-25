import importlib.util
import io
import os
import tempfile
from pathlib import Path

# Tests must never write to the real data folder (the image sets DATA_DIR=/data).
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="printready-test-")

import pytest  # noqa: E402
import trimesh  # noqa: E402


def stl_bytes(mesh: trimesh.Trimesh, ascii: bool = False) -> bytes:
    buf = io.BytesIO()
    mesh.export(buf, file_type="stl_ascii" if ascii else "stl")
    return buf.getvalue()


@pytest.fixture
def cube10() -> trimesh.Trimesh:
    return trimesh.creation.box(extents=(10, 10, 10))


def _load_samples():
    """`samples/make_samples.py`: at /srv/samples in the container, ../../samples on the host."""
    here = Path(__file__).resolve()
    for root in (here.parents[1], here.parents[2]):
        path = root / "samples" / "make_samples.py"
        if path.exists():
            spec = importlib.util.spec_from_file_location("make_samples", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module.SAMPLES, path.parent
    raise RuntimeError("samples/make_samples.py not found; is the samples folder mounted?")


SAMPLES, SAMPLES_DIR = _load_samples()
