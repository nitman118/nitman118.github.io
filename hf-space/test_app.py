"""Tests that run offline: replay mode, the tools, and the LLM loop with a fake model."""

import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

import agent
import app as server
from tools import ToolError, call_tool

client = TestClient(server.app)


def events(resp):
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("HF_TOKEN", raising=False)


def test_health_and_dataset():
    assert client.get("/").json()["llm_configured"] is False
    assert set(client.get("/dataset").json()["tables"]) == {"production", "downtime_events", "sensor_readings", "work_orders"}


@pytest.mark.parametrize(
    "question, expect",
    [
        ("Why did Line 2's OEE drop in the last two weeks?", "Filler F2"),
        ("Which line loses the most time to changeovers?", "Night"),
        ("Was anything unusual on Line 1 in November?", "Main motor M1"),
    ],
)
def test_replay_finds_the_hidden_story(question, expect):
    ev = events(client.post("/investigate", json={"question": question}))
    kinds = [e["type"] for e in ev]
    assert kinds[0] == "notice" and kinds[-1] == "done" and "answer" in kinds
    assert "tool_error" not in kinds
    answer = next(e for e in ev if e["type"] == "answer")["text"]
    assert expect in answer, answer


def test_sql_is_locked_down():
    with pytest.raises(ToolError):
        call_tool("run_sql", {"query": "SELECT * FROM read_csv('/etc/passwd')"})
    with pytest.raises(ToolError):
        call_tool("run_sql", {"query": "SELECT 1; DROP TABLE production"})
    assert call_tool("run_sql", {"query": "SELECT COUNT(*) AS n FROM production"})["result"]["rows"][0]["n"] > 0


def test_bad_input_rejected():
    assert client.post("/investigate", json={"question": "hi"}).status_code == 422


def test_cors():
    ok = client.options("/investigate", headers={"Origin": "https://nitishsingh.com", "Access-Control-Request-Method": "POST"})
    bad = client.options("/investigate", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "https://nitishsingh.com"
    assert "access-control-allow-origin" not in bad.headers


class FakeModel:
    """Plays the language model: asks for two tools (one with a mistake), then answers."""

    def __init__(self):
        self.turn = 0
        self.seen = []
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kw):
        self.seen.append(kw["messages"])
        self.turn += 1
        call = lambda name, args: NS(id=f"c{self.turn}", function=NS(name=name, arguments=json.dumps(args)))
        if self.turn == 1:
            msg = NS(content="Check the OEE trend first.", tool_calls=[call("oee_trend", {"line": "Line 2"})])
        elif self.turn == 2:
            msg = NS(content="Now compare.", tool_calls=[call("compare_periods", {"line": "Line 9", "metric": "oee"})])
        else:
            msg = NS(content="**Finding**\nOEE dropped.", tool_calls=None)
        return NS(choices=[NS(message=msg)])


def test_llm_loop_with_fake_model():
    fake = FakeModel()
    ev = list(agent.run_llm_agent("Why did Line 2 OEE drop?", client=fake))
    kinds = [e["type"] for e in ev]
    assert kinds == ["start", "thought", "tool_call", "tool_result", "thought", "tool_call", "tool_error", "answer"]
    # The tool error went back to the model so it could correct itself.
    last_tool_msg = fake.seen[-1][-1]
    assert last_tool_msg["role"] == "tool" and "error" in last_tool_msg["content"]


def test_llm_failure_falls_back_to_replay(monkeypatch):
    def boom(question, client=None):
        raise RuntimeError("402 out of credits")
        yield

    monkeypatch.setattr(agent, "run_llm_agent", boom)
    kinds = [e["type"] for e in agent.run_agent("Why did Line 2 OEE drop?", use_llm=True)]
    assert kinds[:2] == ["error", "notice"] and kinds[-1] == "answer"
