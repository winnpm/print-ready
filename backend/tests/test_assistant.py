"""Spec 06: the chat assistant, with a scripted fake Claude (no key, no network)."""
import json
import os

import anthropic
import httpx
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app import services
from app.agent import history, runner
from app.agent.tools import BY_NAME, SPECS, TOOLS, run_tool
from app.limits import day_limiter

from .conftest import SAMPLES, stl_bytes
from .test_api import anon, client, fresh, job_of, signed_in  # noqa: F401  (fixtures)

KEY_LIKE = "sk-ant-test-SECRET-123"


# ----------------------------------------------------------- fake Claude ---

class Block:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def model_dump(self, **_):
        return dict(self.__dict__)


def text(t):
    return Block(type="text", text=t)


def tool(name, input=None, id=None):
    return Block(type="tool_use", id=id or f"tu_{name}", name=name, input=input or {})


class FakeStream:
    def __init__(self, blocks):
        self.blocks = blocks

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    @property
    def text_stream(self):
        for b in self.blocks:
            if b.type == "text":
                yield from (b.text[i:i + 7] for i in range(0, len(b.text), 7))

    def get_final_message(self):
        uses = any(b.type == "tool_use" for b in self.blocks)
        return Block(content=self.blocks, stop_reason="tool_use" if uses else "end_turn")


class FakeClient:
    """Replays a script: each item is a list of blocks for one model call, or an exception to raise."""

    def __init__(self, *script):
        self.script = list(script)
        self.calls = []

    @property
    def messages(self):
        return self

    def stream(self, **kwargs):
        self.calls.append(json.loads(json.dumps(kwargs, default=str)))
        step = self.script.pop(0) if self.script else [text("(script ended)")]
        if isinstance(step, Exception):
            raise step
        return FakeStream(step)


@pytest.fixture
def use_fake(monkeypatch):
    def install(*script):
        fake = FakeClient(*script)
        monkeypatch.setattr(runner, "default_client", lambda: fake)
        return fake
    day_limiter.reset()
    return install


def say(client, job, message):
    """Send a message; return the parsed SSE events."""
    r = client.post(f"/api/jobs/{job['job_id']}/chat", json={"message": message})
    assert r.status_code == 200, r.text
    events = []
    for chunk in r.text.strip().split("\n\n"):
        data = next(line[6:] for line in chunk.splitlines() if line.startswith("data: "))
        events.append(json.loads(data))
    return events


def api_error(cls, status):
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("boom", response=httpx.Response(status, request=req), body=None)


# ------------------------------------------------------- Requirements 1-3 ---

def test_a_turn_that_changes_settings(client, use_fake):
    job = job_of(client)
    fake = use_fake(
        [text("I'll make it stronger."), tool("update_settings", {"infill_percent": 40, "walls": 4,
                                                                   "reason": "It holds a shelf."})],
        [text("Done: 40% infill and 4 walls.")],
    )
    events = say(client, job, "It holds a shelf, make it strong")
    kinds = [e["type"] for e in events]
    assert kinds[0] == "text" and "tool_start" in kinds and kinds[-1] == "done"
    done_tool = next(e for e in events if e["type"] == "tool_done")
    assert done_tool["summary"] == "Changed infill to 40%, walls to 4" and not done_tool["is_error"]
    assert events[-1] == {"type": "done", "changed": True, "reload": True}
    after = client.get(f"/api/jobs/{job['job_id']}").json()
    assert after["settings"]["infill_percent"] == 40 and after["settings"]["walls"] == 4
    assert "risks" not in after["stale"]  # the tool re-checked the risks
    # The model saw the part's state, the tool result, and the cached system prompt.
    first = fake.calls[0]
    assert "<part_state>" in first["messages"][-1]["content"] and first["cache_control"] == {"type": "ephemeral"}
    assert fake.calls[1]["messages"][-1]["content"][0]["type"] == "tool_result"


def test_conversation_is_saved_and_cleared(client, use_fake):
    job = job_of(client)
    use_fake([text("Hello! Ask me about your part.")])
    say(client, job, "hi")
    got = client.get(f"/api/jobs/{job['job_id']}/chat").json()
    assert [(e["role"], e["text"]) for e in got["entries"]] == [("user", "hi"), ("assistant", "Hello! Ask me about your part.")]
    assert got["enabled"] is True
    assert client.delete(f"/api/jobs/{job['job_id']}/chat").status_code == 204
    assert client.get(f"/api/jobs/{job['job_id']}/chat").json()["entries"] == []


def test_only_the_last_messages_go_to_the_model(client, use_fake, monkeypatch):
    monkeypatch.setattr(runner, "ASSISTANT_HISTORY", 4)
    job = job_of(client)
    entries = []
    for i in range(6):
        entries += [history.Entry(role="user", text=f"q{i}"), history.Entry(role="assistant", text=f"a{i}")]
    history.save(job["job_id"], entries)
    fake = use_fake([text("ok")])
    say(client, job, "latest")
    sent = fake.calls[0]["messages"]
    assert [m["content"] for m in sent[:-1]] == ["q4", "a4", "q5", "a5"]
    assert "latest" in sent[-1]["content"]


def test_invalid_tool_input_is_reported_and_the_turn_goes_on(client, use_fake):
    job = job_of(client)
    fake = use_fake([tool("update_settings", {"infill_percent": 400, "reason": "x y z"})],
                    [text("That value was out of range, so I left infill alone.")])
    events = say(client, job, "set infill to 400")
    bad = next(e for e in events if e["type"] == "tool_done")
    assert bad["is_error"] and "invalid input" in bad["summary"]
    result = fake.calls[1]["messages"][-1]["content"][0]
    assert result["is_error"] and "infill_percent" in result["content"]
    assert events[-1]["type"] == "done" and events[-1]["changed"] is False


def test_unknown_material_is_an_error_result(client, use_fake):
    job = job_of(client)
    use_fake([tool("update_settings", {"material_id": "unobtainium", "reason": "Asked for it."})], [text("No.")])
    bad = next(e for e in say(client, job, "use unobtainium") if e["type"] == "tool_done")
    assert bad["is_error"] and "unobtainium" in bad["summary"]


def test_round_limit_ends_with_a_summary(client, use_fake, monkeypatch):
    monkeypatch.setattr(runner, "ASSISTANT_MAX_ROUNDS", 2)
    job = job_of(client)
    fake = use_fake([tool("check_risks", id="a")], [tool("check_risks", id="b")], [text("Here is what I found.")])
    events = say(client, job, "check everything")
    assert sum(e["type"] == "tool_start" for e in events) == 2
    assert fake.calls[2]["tool_choice"] == {"type": "none"}
    assert events[-1]["type"] == "done"


def test_scaling_needs_the_users_confirmation(client, use_fake):
    job = job_of(client, "08_designed_in_inches.stl")
    use_fake([tool("scale_model", {"factor": 25.4, "user_confirmed": False})], [text("Shall I scale it by 25.4?")])
    refused = next(e for e in say(client, job, "is the size right?") if e["type"] == "tool_done")
    assert refused["is_error"]
    assert client.get(f"/api/jobs/{job['job_id']}").json()["stats"]["size"][0] == pytest.approx(2, abs=0.01)
    use_fake([tool("scale_model", {"factor": 25.4, "user_confirmed": True})], [text("Scaled.")])
    ok = next(e for e in say(client, job, "yes, scale it by 25.4") if e["type"] == "tool_done")
    assert not ok["is_error"]
    assert client.get(f"/api/jobs/{job['job_id']}").json()["stats"]["size"][0] == pytest.approx(50.8, abs=0.01)


def test_context_then_recommend(client, use_fake):
    job = job_of(client, "02_overhang_wedge.stl")
    use_fake([tool("update_part_context", {"use": "load_bearing", "environment": "outdoors"}, id="c"),
              tool("recommend_settings", id="r")],
             [text("For an outdoor bracket I picked PETG.")])
    events = say(client, job, "it's a bracket for my balcony")
    summaries = [e["summary"] for e in events if e["type"] == "tool_done"]
    assert summaries[0].startswith("Noted use load bearing") and summaries[1].startswith("Recommended settings")
    after = client.get(f"/api/jobs/{job['job_id']}").json()
    assert after["context"]["use"] == "load_bearing" and after["settings"]["infill_percent"] == 40


def test_read_only_tools_do_not_count_as_changes(client, use_fake):
    job = job_of(client)
    use_fake([tool("rank_materials", id="m"), tool("find_orientations", id="o")], [text("PLA is fine.")])
    events = say(client, job, "which material?")
    assert all(not e["is_error"] for e in events if e["type"] == "tool_done")
    assert events[-1] == {"type": "done", "changed": False, "reload": True}


def test_estimate_tool_slices(client, use_fake):
    job = job_of(client)
    use_fake([tool("estimate_print")], [text("About a quarter of an hour.")])
    done = next(e for e in say(client, job, "how long?") if e["type"] == "tool_done")
    assert done["summary"].startswith("Sliced:")
    assert client.get(f"/api/jobs/{job['job_id']}").json()["results"]["estimate"]["source"] == "slicer"


# ------------------------------------------------------- Requirement 4 ---

def test_switched_off_without_a_key(client, monkeypatch):
    monkeypatch.setattr(runner, "default_client", lambda: None)
    job = job_of(client)
    r = client.post(f"/api/jobs/{job['job_id']}/chat", json={"message": "hi"})
    assert r.status_code == 503 and r.json() == {"detail": "The assistant is switched off on this server."}
    assert client.get(f"/api/jobs/{job['job_id']}/chat").json()["enabled"] is False
    assert client.get("/api/health").json()["assistant"] in (True, False)


@pytest.mark.parametrize("error, words", [
    (api_error(anthropic.RateLimitError, 429), "busy right now"),
    (api_error(anthropic.InternalServerError, 529), "busy right now"),
    (api_error(anthropic.InternalServerError, 500), "code 500"),
    (anthropic.APITimeoutError(request=httpx.Request("POST", "https://api.anthropic.com")), "could not be reached"),
])
def test_api_failures_are_explained_and_history_kept(client, use_fake, error, words):
    job = job_of(client)
    use_fake([text("Let me change that."), tool("update_settings", {"walls": 3, "reason": "Stronger walls."})], error)
    events = say(client, job, "add a wall")
    assert events[-1]["type"] == "error" and words in events[-1]["message"]
    assert events[-1]["reload"] is True
    entries = client.get(f"/api/jobs/{job['job_id']}/chat").json()["entries"]
    assert entries[-1]["text"].startswith("Let me change that.") and words in entries[-1]["error"]
    assert entries[-1]["tools"][0]["summary"] == "Changed walls to 3"
    assert client.get(f"/api/jobs/{job['job_id']}").json()["settings"]["walls"] == 3  # the change made is kept


def test_one_turn_at_a_time(client, use_fake):
    job = job_of(client)
    use_fake([text("hi")])
    services.store.start(f"{job['job_id']}chat", "answered")
    try:
        r = client.post(f"/api/jobs/{job['job_id']}/chat", json={"message": "hi"})
        assert r.status_code == 409 and "already" in r.json()["detail"]
    finally:
        services.store.finish(f"{job['job_id']}chat")


# ------------------------------------------------------- Requirement 5 ---

def test_per_workspace_and_server_limits(client, anon, use_fake, monkeypatch):
    import app.routes.chat as chat_route
    job = job_of(client)
    monkeypatch.setattr(chat_route, "ASSISTANT_PER_HOUR", 2)
    use_fake([text("1")], [text("2")])
    say(client, job, "one")
    say(client, job, "two")
    r = client.post(f"/api/jobs/{job['job_id']}/chat", json={"message": "three"})
    assert r.status_code == 429 and "messages to the assistant" in r.json()["detail"]
    # The server-wide daily cap applies across workspaces.
    monkeypatch.setattr(chat_route, "ASSISTANT_PER_HOUR", 100)
    monkeypatch.setattr(chat_route, "ASSISTANT_PER_DAY", 2)
    other = signed_in(anon)
    other_job = job_of(other)
    r = other.post(f"/api/jobs/{other_job['job_id']}/chat", json={"message": "hi"})
    assert r.status_code == 429 and "on this server today" in r.json()["detail"]


def test_message_length_is_limited(client, use_fake):
    job = job_of(client)
    use_fake([text("x")])
    r = client.post(f"/api/jobs/{job['job_id']}/chat", json={"message": "x" * 2001})
    assert r.status_code == 422


def test_reply_size_and_model_come_from_config(client, use_fake):
    job = job_of(client)
    fake = use_fake([text("ok")])
    say(client, job, "hi")
    assert fake.calls[0]["max_tokens"] == 800 and fake.calls[0]["model"] == services.SETTINGS.claude_model


# ------------------------------------------------------- Requirement 6 ---

def test_other_workspaces_part_is_404(client, anon, use_fake):
    job = job_of(client)
    use_fake([text("x")])
    other = signed_in(anon)
    assert other.post(f"/api/jobs/{job['job_id']}/chat", json={"message": "hi"}).status_code == 404
    assert other.get(f"/api/jobs/{job['job_id']}/chat").status_code == 404


def test_key_never_leaves_the_server(client, use_fake, monkeypatch, fresh):
    import dataclasses
    monkeypatch.setattr(services, "SETTINGS", dataclasses.replace(services.SETTINGS, anthropic_api_key=KEY_LIKE))
    job = job_of(client)
    use_fake([text("ok")], api_error(anthropic.AuthenticationError, 401))
    seen = json.dumps(say(client, job, "hi")) + json.dumps(say(client, job, "again"))
    seen += client.get(f"/api/jobs/{job['job_id']}/chat").text + client.get(f"/api/jobs/{job['job_id']}").text
    assert KEY_LIKE not in seen
    for root, _, files in os.walk(fresh):
        for name in files:
            assert KEY_LIKE.encode() not in open(os.path.join(root, name), "rb").read(), name


def test_tool_specs_are_well_formed():
    names = [s["name"] for s in SPECS]
    assert len(names) == len(set(names)) == len(TOOLS)
    for s in SPECS:
        assert s["description"] and s["input_schema"]["type"] == "object"
        assert "$defs" not in json.dumps(s["input_schema"])  # plain schemas, no references


# ------------------------------------------------------- property test ---

json_values = st.recursive(st.none() | st.booleans() | st.integers(-1000, 1000) | st.floats(-1e6, 1e6, allow_nan=False)
                           | st.text(max_size=20), lambda c: st.lists(c, max_size=3) | st.dictionaries(st.text(max_size=8), c, max_size=3),
                           max_leaves=6)
field_names = st.sampled_from(sorted({f for t in TOOLS for f in t.input_model.model_fields} | {"bogus"}))


_PART: dict = {}


def _one_part():
    """One workspace and part per fresh database, reused by every Hypothesis example."""
    if _PART.get("db") is not services.db:
        ws, _ = services.db.create_workspace()
        job = services.upload(ws, "cube.stl", stl_bytes(SAMPLES["01_calibration_cube.stl"][0]()))
        _PART.update(db=services.db, ws=ws, job_id=job.job_id)
    return _PART["ws"], _PART["job_id"]


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.sampled_from(sorted(n for n in BY_NAME if n != "estimate_print")) | st.text(max_size=12),
       st.dictionaries(field_names, json_values, max_size=4) | json_values)
def test_run_tool_never_raises(fresh, name, raw):
    ws, job_id = _one_part()
    outcome = run_tool(ws, job_id, name, raw)
    assert isinstance(outcome.summary, str) and isinstance(outcome.result, dict)
    json.dumps(outcome.result, default=str)


# ------------------------------------------------------------- live test ---

@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="needs ANTHROPIC_API_KEY (spends a little credit)")
def test_live_claude_answers_from_tools(client):
    job = job_of(client, "04_tall_pin.stl")
    events = say(client, job, "Is anything wrong with this part? Answer in one sentence.")
    assert events[-1]["type"] == "done", events[-1]
    reply = "".join(e["text"] for e in events if e["type"] == "text").lower()
    assert reply.strip()
    assert any(w in reply for w in ("tall", "thin", "wobble", "tip", "narrow", "slender"))
