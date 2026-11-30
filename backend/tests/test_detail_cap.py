"""Spec 09: the triangle cap. Memory grows with the triangle count, so it is capped for every format."""
import io
import zipfile

import pytest
import trimesh

from app.geometry import TooDetailed, TooLarge, load_model

from .conftest import stl_bytes
from .test_api import anon, client, fresh  # noqa: F401  (fixtures)

BALL = trimesh.creation.icosphere(subdivisions=3)  # 1,280 triangles


def exported(fmt: str) -> bytes:
    buf = io.BytesIO()
    BALL.export(buf, file_type=fmt)
    return buf.getvalue()


@pytest.mark.parametrize("name,data", [
    ("ball.stl", stl_bytes(BALL)),
    ("ball.stl", stl_bytes(BALL, ascii=True)),
    ("ball.obj", exported("obj")),
    ("ball.3mf", exported("3mf")),
])
def test_a_model_over_the_cap_is_refused_in_every_format(name, data):
    with pytest.raises(TooDetailed, match="up to 1,000 triangles. Simplify it"):
        load_model(name, data, max_triangles=1_000)
    assert len(load_model(name, data, max_triangles=1_280).mesh.faces) == 1280  # at the cap is fine
    assert len(load_model(name, data).mesh.faces) == 1280                       # no cap


def test_stl_counts_are_exact_in_the_message():
    with pytest.raises(TooDetailed, match="has 1,280 triangles"):
        load_model("ball.stl", stl_bytes(BALL), max_triangles=1_000)


def test_a_3mf_that_unzips_far_bigger_than_the_cap_is_refused_before_reading(monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("3D/3dmodel.model", b"<model>" + b" " * 5_000_000 + b"</model>")  # a 5 MB 'bomb', zips to KB
    data = buf.getvalue()
    assert len(data) < 50_000
    called = []
    monkeypatch.setattr("app.geometry.load._read_mesh", lambda *a: called.append(1))
    with pytest.raises(TooDetailed, match="more triangles than this server"):
        load_model("bomb.3mf", data, max_triangles=1_000)
    assert not called


def test_too_detailed_is_a_413_with_the_message(client, monkeypatch):
    from app import services
    monkeypatch.setattr(services, "SETTINGS", services.SETTINGS.__class__(
        **{**services.SETTINGS.__dict__, "max_triangles": 1_000}))
    r = client.post("/api/jobs", files={"file": ("ball.stl", stl_bytes(BALL), "model/stl")})
    assert r.status_code == 413 and "Simplify it" in r.json()["detail"]
    assert issubclass(TooDetailed, TooLarge)
