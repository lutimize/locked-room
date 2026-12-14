"""Each fix is pinned by the failure it was written for."""
import json

from locked_room import model
from locked_room.agent import STILL_LOCKED, play
from locked_room.solver import solve
from locked_room.world import make_room

from test_tracing import scripted


def test_keep_going_answers_the_question_nobody_is_there_to_answer():
    path = solve(make_room(1))

    def chatty(messages, tools, seed, one_call=False):
        if len(messages) == 2:
            return {"model": model.MODEL, "message": {"role": "assistant", "content": "What would you like to examine first?"},
                    "finish_reason": "stop", "usage": {"input": 1, "output": 1, "cached": 0}}
        return play_on(messages, tools, seed)

    play_on = scripted(path)
    assert play(1, "v1", chat=chatty)["ended"] == "stopped calling tools"
    play_on = scripted(path)
    assert play(1, "v2", chat=chatty)["escaped"]
    assert "door is still closed" in STILL_LOCKED


def test_a_cut_off_call_never_stays_in_the_history():
    """v1 kept `{` in the conversation, and the model server answered the NEXT request with HTTP 500."""
    histories = {}
    for variant in ("v1", "v2"):
        inner = scripted([("examine", "{"), ("look_around", {})])

        def chat(messages, tools, seed, one_call=False):
            histories[variant] = json.loads(json.dumps(messages))
            return inner(messages, tools, seed)

        play(1, variant, max_calls=2, chat=chat)

    def broken_arguments(history):
        bad = 0
        for m in history:
            for c in m.get("tool_calls") or []:
                try:
                    json.loads(c["function"]["arguments"])
                except ValueError:
                    bad += 1
        return bad

    assert broken_arguments(histories["v1"]) == 1
    assert broken_arguments(histories["v2"]) == 0


def test_next_step_hints_only_name_things_in_sight():
    room = make_room(1)
    hidden = [t.name for t in room.things.values() if t.inside]
    assert hidden
    calls = [("examine", {"thing": "moon"}), ("use_key", {"key": "brass key", "target": "door"})]
    bare, helped = (play(1, v, max_calls=2, chat=scripted(calls))["steps"] for v in ("v2", "v3"))
    assert bare[0]["result"] == "You see no 'moon' here."
    assert "exact names" in helped[0]["result"]
    assert not any(name in helped[0]["result"] for name in hidden)
    assert helped[1]["result"].endswith("take it first.")


def test_hints_do_not_change_what_a_call_does():
    for seed in (1, 4, 9):
        path = solve(make_room(seed))
        for variant in ("v1", "v2", "v3", "v4"):
            r = play(seed, variant, chat=scripted(path))
            assert r["escaped"] and r["tool_calls"] == len(path) and r["wasted_calls"] == 0


def test_notebook_speaks_only_on_a_repeat_and_only_about_things_in_sight():
    room = make_room(1)
    hidden = [t.name for t in room.things.values() if t.inside]
    look = ("look_around", {})
    first, second = play(1, "v4", max_calls=2, chat=scripted([look, look]))["steps"]
    assert "Not tried yet" not in first["result"]
    assert second["effect"] == "repeat" and "Not tried yet" in second["result"]
    assert not any(name in second["result"] for name in hidden)


def test_notebook_does_not_reveal_which_containers_are_locked():
    """Before the agent has found out, a locked container is listed like any other."""
    room = make_room(1)
    locked = [t.name for t in room.things.values() if t.kind == "container" and not t.inside and (t.lock_key or t.lock_code)]
    assert locked
    look = ("look_around", {})
    told = play(1, "v4", max_calls=2, chat=scripted([look, look]))["steps"][1]["result"]
    assert all(f"open the {name}" in told for name in locked)


def test_tool_call_budget_counts_every_call_in_a_reply():
    """v1 may ask for many calls at once, so a limit on model calls alone gives it more moves than v4."""
    many = {"message": {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c{i}", "type": "function", "function": {"name": "look_around", "arguments": "{}"}} for i in range(5)]},
        "usage": {"input": 10, "output": 5, "cached": 0}, "model": "fake", "finish_reason": "tool_calls"}
    r = play(1, "v1", max_calls=9, max_steps=7, chat=lambda *a, **k: json.loads(json.dumps(many)))
    assert (r["tool_calls"], r["model_calls"], r["ended"]) == (7, 2, "call limit")
