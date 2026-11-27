"""Spec 09: what hosting needs from the app."""
import threading
import time

import pytest
from starlette.requests import Request

from app import auth, main
from app.limits import BUSY_MESSAGE, HeavyGate, TooMany

from .test_api import anon, client, fresh  # noqa: F401  (fixtures)


def request_with(forwarded: str | None, peer: str = "10.0.0.5") -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded is not None else []
    return Request({"type": "http", "headers": headers, "client": (peer, 1234)})


def test_behind_the_proxy_the_address_is_the_one_the_proxy_wrote(monkeypatch):
    monkeypatch.setattr(auth, "TRUST_PROXY", True)
    # A client sends its own header; Caddy appends the real address last.
    assert auth.client_address(request_with("1.2.3.4, 203.0.113.9")) == "203.0.113.9"
    assert auth.client_address(request_with("203.0.113.9")) == "203.0.113.9"
    assert auth.client_address(request_with(None)) == "10.0.0.5"


def test_without_a_proxy_the_header_is_ignored(monkeypatch):
    monkeypatch.setattr(auth, "TRUST_PROXY", False)
    assert auth.client_address(request_with("1.2.3.4")) == "10.0.0.5"


def test_the_gate_lets_one_heavy_step_run_and_turns_away_a_long_wait():
    gate = HeavyGate(1, wait_s=0.2)
    inside = threading.Event()
    release = threading.Event()

    def hold():
        with gate:
            inside.set()
            release.wait(5)

    t = threading.Thread(target=hold)
    t.start()
    inside.wait(5)
    start = time.monotonic()
    with pytest.raises(TooMany, match=BUSY_MESSAGE):
        with gate:
            pass
    assert time.monotonic() - start >= 0.19
    release.set()
    t.join()
    with gate:  # free again
        pass


def test_the_gate_is_reentrant_so_a_step_can_call_another():
    gate = HeavyGate(1, wait_s=0.1)

    @gate
    def slice_():
        return "sliced"

    @gate
    def saver():
        return slice_()

    assert saver() == "sliced"
    with gate:
        pass


def test_a_busy_server_answers_429_in_plain_words(client, monkeypatch):
    from app import services

    def busy(*_, **__):
        raise TooMany(BUSY_MESSAGE)
    monkeypatch.setattr(services, "load_model", busy)
    r = client.post("/api/jobs", files={"file": ("a.stl", b"solid a\nendsolid a\n", "model/stl")})
    assert r.status_code == 429 and r.json()["detail"] == BUSY_MESSAGE


def test_health_says_whether_the_slicer_is_installed(anon):
    body = anon.get("/api/health").json()
    assert body["ok"] is True and isinstance(body["slicer"], bool) and body["max_upload_mb"] > 0


def test_idle_workspaces_are_cleaned_at_start_and_daily(monkeypatch):
    import asyncio
    calls = []
    monkeypatch.setattr(main.services, "remove_idle_workspaces", lambda: calls.append(1) or 0)
    monkeypatch.setattr(main, "CLEAN_EVERY_S", 0.01)

    async def run():
        task = asyncio.create_task(main._clean_daily())
        await asyncio.sleep(0.1)
        task.cancel()
    asyncio.run(run())
    assert len(calls) >= 3
