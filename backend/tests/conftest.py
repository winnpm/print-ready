import io
import os
import tempfile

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
