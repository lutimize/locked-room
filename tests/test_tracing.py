"""Runs the real agent loop and the real Sentry SDK against a local stand-in for Sentry. No account, no model."""
import getpass
import json
import os
import pathlib
import socket

import pytest
import sentry_sdk

from locked_room import model, tracing
from locked_room.agent import play
from locked_room.solver import solve
from locked_room.world import make_room
from tools.fake_sentry import FakeSentry


def scripted(calls):
    """A fake model that asks for the given (tool, arguments) calls one by one, then just talks."""
    todo = iter(calls)

    def chat(messages, tools, seed, one_call=False):
        call = next(todo, None)
        message = {"role": "assistant", "content": "" if call else "I give up."}
        if call:
            args = call[1] if isinstance(call[1], str) else json.dumps(call[1])
            message["tool_calls"] = [{"id": f"c{len(messages)}", "type": "function",
                                      "function": {"name": call[0], "arguments": args}}]
        return {"model": model.MODEL, "message": message, "finish_reason": "tool_calls" if call else "stop",
                "usage": {"input": 100, "output": 10, "cached": 80}}
    return chat


@pytest.fixture
def sentry(monkeypatch):
    server = FakeSentry().start()
    monkeypatch.setenv("SENTRY_DSN", server.dsn)
    assert tracing.init("locked-room@test")
    yield server
    sentry_sdk.get_client().close()
    sentry_sdk.get_global_scope().set_client(None)
    server.shutdown()


def by_op(server, op):
    tracing.flush()
    return [s for s in server.spans if s["attributes"].get("sentry.op") == f"gen_ai.{op}"]


def test_a_run_is_one_trace_with_model_and_tool_calls_under_the_agent(sentry):
    path = solve(make_room(1))
    result = play(1, chat=scripted(path))
    assert result["escaped"] and result["wasted_calls"] == 0 and result["tool_calls"] == len(path)

    [agent], chats, tools = by_op(sentry, "invoke_agent"), by_op(sentry, "chat"), by_op(sentry, "execute_tool")
    assert len(chats) == len(tools) == len(path)
    assert {s["trace_id"] for s in [agent, *chats, *tools]} == {result["trace_id"]}
    assert {s["parent_span_id"] for s in [*chats, *tools]} == {agent["span_id"]}
    assert len({s["attributes"]["gen_ai.conversation.id"] for s in [agent, *chats, *tools]}) == 1
    assert agent["name"] == "invoke_agent Locked Room"

    c = chats[0]["attributes"]
    assert (c["gen_ai.usage.input_tokens"], c["gen_ai.usage.output_tokens"]) == (100, 10)
    assert c["gen_ai.usage.cache_read.input_tokens"] == 80
    assert json.loads(c["gen_ai.input.messages"])[0]["role"] == "user"
    assert json.loads(c["gen_ai.output.messages"])[0]["parts"][0]["type"] == "tool_call"

    tools.sort(key=lambda s: s["start_timestamp"])
    assert [t["attributes"]["room.steps_left"] for t in tools] == list(range(len(path) - 1, -1, -1))
    assert {t["attributes"]["room.effect"] for t in tools} == {"progress"}


def test_a_stuck_run_is_an_error_and_says_how_far_the_door_was(sentry):
    look = ("look_around", {})
    result = play(1, chat=scripted([look, look, look]))
    assert not result["escaped"] and result["ended"] == "stopped calling tools"
    [agent] = by_op(sentry, "invoke_agent")
    assert agent["status"] == "error" and agent["attributes"]["room.steps_left"] == 7
    effects = [t["attributes"]["room.effect"] for t in by_op(sentry, "execute_tool")]
    assert sorted(effects) == ["explore", "repeat", "repeat"]
    assert agent["attributes"]["room.llm_spend_wasted"] == 220


def test_no_attribute_name_looks_like_a_secret_to_sentry(sentry):
    """Sentry's default data scrubber dropped `room.tokens_for_call`: 'token' in a custom name looks like a credential."""
    play(1, chat=scripted(solve(make_room(1))))
    tracing.flush()
    ours = {k for s in sentry.spans for k in s["attributes"] if k.startswith("room.")}
    assert "room.llm_spend" in ours
    assert not [k for k in ours if any(w in k for w in ("token", "secret", "passw", "auth", "key", "credential", "session"))]


def test_a_model_server_error_lands_on_the_chat_span(sentry):
    def broken(messages, tools, seed, one_call=False):
        raise model.ModelError("HTTP 500: nope")
    result = play(1, chat=broken)
    assert result["ended"] == "model error"
    [chat] = by_op(sentry, "chat")
    assert chat["status"] == "error" and chat["attributes"]["error.type"] == "ModelError"


def test_nothing_about_this_machine_is_sent(sentry):
    play(1, chat=scripted(solve(make_room(1))))
    tracing.flush()
    sent = b"".join(sentry.raw).decode("utf-8").lower()
    assert "locked room" in sent
    here = pathlib.Path(__file__).resolve().parents[1]
    for private in (socket.gethostname(), str(here), here.as_posix(), str(pathlib.Path.home()), "user.name", "user.email",
                    "user.ip"):
        assert json.dumps(private)[1:-1].lower() not in sent, private
    if len(getpass.getuser()) > 4:
        assert getpass.getuser().lower() not in sent


def test_without_a_dsn_the_agent_still_plays(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert tracing.init("locked-room@test") is False
    assert not sentry_sdk.is_initialized()
    assert play(1, chat=scripted(solve(make_room(1))))["escaped"]
    assert "SENTRY_DSN" not in os.environ
