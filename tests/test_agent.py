"""The agent loop, with a scripted stand-in for the model. The studies are real."""
import json
from types import SimpleNamespace as NS

import pytest

pytest.importorskip("anthropic")
from fpa import agent  # noqa: E402
from fpa.engine import StudyError  # noqa: E402


class Script:
    """Plays fixed replies and keeps what it was sent."""

    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **kw):
        self.sent.append(kw | {"messages": list(kw["messages"])})
        r = self.replies.pop(0)
        return r(kw) if callable(r) else r


def use(*calls):
    return NS(stop_reason="tool_use", content=[NS(type="tool_use", id=f"t{i}", name=n, input=a) for i, (n, a) in enumerate(calls)])


def text(s):
    return NS(stop_reason="end_turn", content=[NS(type="text", text=s)])


def ask(*replies, question="How loaded is the feeder?"):
    s = Script(*replies)
    return agent.ask(question, client=s, say=lambda _: None), s


def test_tool_results_come_from_the_study():
    from fpa.studies.loadflow import run_loadflow
    a, s = ask(use(("loadflow", {"network": "ieee13"}), ("qa", {"network": "ieee13"})), text("Done."))
    results = s.sent[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["t0", "t1"]
    assert json.loads(results[0]["content"]) == json.loads(json.dumps(run_loadflow("ieee13")))
    assert a.unsupported == []


def test_history_only_grows():
    _, s = ask(use(("qa", {"network": "ieee13"})), text("It is 4321 kW."), text("Done."))
    for a, b in zip(s.sent, s.sent[1:]):
        assert b["messages"][:len(a["messages"])] == a["messages"]


def test_invented_number_is_sent_back_then_flagged():
    a, s = ask(use(("loadflow", {"network": "ieee13"})), text("Loading is 87.31%."), text("Loading is 87.31%."))
    assert "87.31%" in s.sent[2]["messages"][-1]["content"]
    assert a.unsupported == ["87.31%"]


def test_corrected_answer_passes():
    a, _ = ask(text("Loading is 87.31%."), text("I have not run a study."))
    assert a.unsupported == [] and a.text == "I have not run a study."


def test_bad_input_goes_back_as_an_error():
    _, s = ask(use(("loadflow", {"network": "ieee34"}), ("restore", {"network": "ieee13", "section": "S2"}),
                   ("rm", {}), ("loadflow", {"network": "ieee13", "load_mult": -1})), text("Sorry."))
    assert all(r["is_error"] for r in s.sent[1]["messages"][-1]["content"])


def test_numbers_in_a_failed_call_do_not_count():
    a, _ = ask(use(("hosting", {"network": "ieee13", "buses": ["98765"]})), text("Bus 98765."), text("Bus 98765."))
    assert a.unsupported == ["98765"]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_early_stop_runs_no_tool(stop):
    r = use(("qa", {"network": "ieee13"}))
    r.stop_reason = stop
    with pytest.raises(StudyError, match=stop):
        ask(r)


def test_turn_limit():
    with pytest.raises(StudyError, match="no answer"):
        ask(*[use(("nothing", {}))] * agent.MAX_TURNS)


@pytest.mark.parametrize("answer, bad", [
    ("Line l115 is at 119%, and S2 and SW7 stay as they are.", []),
    ("Line l115 is at 119.2%.", []),
    ("1. The 123-bus feeder can take 1.76 MW, or 1,760 kW.", []),
    ("It can take 1.8 MW.", []),
    ("It can take 1.7 MW.", ["1.7 MW"]),
    ("Loading is 120%.", ["120%"]),
    ("The lowest voltage is 0.955 pu.", []),
    ("The lowest voltage is 0.95 pu.", ["0.95"]),
    ("It costs 42 dollars.", ["42"]),
])
def test_number_check(answer, bad):
    assert agent.unsupported(answer, [json.dumps({"loading": 1.192, "kw": 1760, "v": 0.9553})]) == bad


def test_every_skill_is_in_the_prompt_and_tools_match_the_cli():
    p = agent.system_prompt()
    assert p == agent.system_prompt()
    for f in (agent.ROOT / "skills").glob("*/SKILL.md"):
        assert f.read_text() in p
    from fpa import cli
    source = open(cli.__file__).read()
    for t in agent.TOOLS:
        assert t.name == "read_report" or f'"{t.name.replace("_", "-")}"' in source


@pytest.mark.parametrize("name, args", [
    ("qa", {"network": "ieee123"}), ("validate", {"network": "ieee13"}), ("fixes", {"network": "ieee13"}),
    ("hosting", {"network": "ieee123", "buses": ["83"]}), ("faults", {"network": "ieee13", "buses": ["675"]}),
    ("protection", {"network": "ieee13", "buses": ["675"]}), ("der_protection", {"network": "ieee13", "buses": ["675"], "kw": 500}),
    ("restore", {"network": "ieee13"}), ("restore", {"network": "ieee123", "section": "S2", "load_mult": 0.7}),
    ("transfer", {"load_mult": 0.7}), ("protection_options", {}), ("cia", {"application": "004-incomplete"}),
    ("event", {"network": "ieee13"}), ("read_report", {"name": "forecast"})])
def test_each_tool_runs(name, args):
    out = next(t for t in agent.TOOLS if t.name == name).call(args)
    assert len(out) > 200 and len(out) < 40_000


def test_request_through_the_real_sdk():
    """The installed SDK builds the request and reads the reply; only the network is replaced."""
    import anthropic
    import httpx2
    sent = []
    replies = [("tool_use", [{"type": "thinking", "thinking": "", "signature": "abc"},
                             {"type": "tool_use", "id": "toolu_1", "name": "qa", "input": {"network": "ieee13"}}]),
               ("end_turn", [{"type": "text", "text": "The model solves."}])]

    def handler(request):
        sent.append(json.loads(request.content))
        stop, content = replies[len(sent) - 1]
        return httpx2.Response(200, json={"id": "msg_1", "type": "message", "role": "assistant", "model": agent.MODEL, "content": content,
                                         "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})

    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
    a = agent.ask("Is the model fine?", client=anthropic.Anthropic(api_key="test", http_client=http), say=lambda _: None)
    assert a.text == "The model solves."
    assert [t["name"] for t in sent[0]["tools"]] == [t.name for t in agent.TOOLS]
    assert sent[0]["fallbacks"] == "default" and sent[0]["output_config"] == {"effort": "medium"}
    assert sent[1]["messages"][1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "abc"}
    assert sent[1]["messages"][2]["content"][0]["tool_use_id"] == "toolu_1"
