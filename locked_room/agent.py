"""The agent loop: ask the model, run the tool it picked, put the result back, repeat until the door opens."""
from __future__ import annotations

import inspect
import json
import time
from dataclasses import replace

from . import model, tracing
from .solver import distance
from .world import ACTIONS, Outcome, Room, State, make_room

GOAL = "You are locked in. Find a way to open the door and get out."
SYSTEM = ("You are in an escape room. Act only through the tools, one call at a time. "
          "Keys and codes are hidden in the room. The run ends when the door is open.")


def _tool(name: str, description: str, **params: str) -> dict:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": {k: {"type": "string", "description": v} for k, v in params.items()},
        "required": list(params)}}}


TOOLS = [
    _tool("look_around", "List everything in plain sight and what you carry."),
    _tool("examine", "Look closely at a thing, or behind and under it.", thing="Name of the thing"),
    _tool("open", "Open a container or the door.", thing="Name of the container, or 'door'"),
    _tool("take", "Pick up an item.", item="Name of the item"),
    _tool("use_key", "Unlock something with a key you carry.", key="Name of the key", target="What to unlock"),
    _tool("enter_code", "Type a 4-digit code on a keypad.", target="What to unlock", code="The 4 digits"),
]

# Each variant adds one group of fixes, so each group can be measured on its own. Reasons: README, "What the traces showed".
VARIANTS = {
    "v1": frozenset(),
    "v2": frozenset({"one_call", "keep_going"}),
    "v3": frozenset({"one_call", "keep_going", "next_step"}),
    "v4": frozenset({"one_call", "keep_going", "next_step", "notebook"}),
}
STILL_LOCKED = "Nobody is here to answer. The door is still closed. Make the next tool call."
DESCRIPTIONS = {t["function"]["name"]: t["function"]["description"] for t in TOOLS}


def act(room: Room, state: State, name: str, args: dict) -> Outcome:
    """Run one tool call against the world. Anything the world cannot run is refused, never raised."""
    if name not in ACTIONS:
        return Outcome(state, f"There is no tool called '{name}'.", False)
    fn = getattr(room, name)
    wanted = [p for p in inspect.signature(fn).parameters if p != "s"]
    if sorted(args) != sorted(wanted):
        return Outcome(state, f"{name} needs exactly these arguments: {', '.join(wanted) or 'none'}.", False)
    return fn(state, **{k: str(v) for k, v in args.items()})


def next_step(room: Room, state: State, name: str, args: dict, out: Outcome) -> str:
    """What the agent can already know but the bare answer leaves out. Uses only things in sight, never the solver."""
    if out.text.endswith("is closed but not locked."):
        return " You can open it."
    if not out.ok and "You see no '" in out.text:
        seen = sorted(n for n in room.things if room.visible(state, n))
        return f" Use one of these exact names: {', '.join(seen)}."
    if name == "use_key" and out.text.startswith("You do not carry") and room.visible(state, str(args.get("key"))):
        return " It is in sight: take it first."
    return ""


def untried(room: Room, state: State, heard: set) -> list:
    """Things in sight the agent has not tried yet, from its own history. Says nothing it was not already told."""
    todo = []
    for name, t in room.things.items():
        if not room.visible(state, name) or name in state.inventory:
            continue
        if t.kind in ("container", "door"):
            if name not in state.opened and not any(h.startswith(f"The {name} is locked") for h in heard):
                todo.append(f"open the {name}")
        elif t.kind == "cover" and name not in state.opened:
            todo.append(f"examine the {name}")
        elif t.kind == "note" and t.code not in state.codes:
            todo.append(f"examine the {name}")
        elif t.kind == "key":
            todo.append(f"take the {name}")
    return sorted(todo)


def effect_of(before: State, out: Outcome, steps_before: int, steps_after: int, heard: set) -> str:
    """What one tool call was worth. Decided by the world, not by the model and not by the tool's own status."""
    if steps_after < steps_before:
        return "progress"
    if out.text in heard and out.state == before:
        return "repeat"  # the world did not move and the agent already had this answer
    if not out.ok:
        return "refused"
    return "explore"


def play(seed: int, variant: str = "v1", trial: int = 1, max_calls: int = 40, chat=model.chat,
         run_id: str = "local", max_steps: int | None = None) -> dict:
    room, state = make_room(seed), State()
    fixes = VARIANTS[variant]
    best = distance(room, state)
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": GOAL}]
    heard: set = set()
    steps = []
    tokens = {"input": 0, "output": 0, "cached": 0}
    ended, last_reply = "call limit", ""
    common = {"room.seed": seed, "room.trial": trial, "room.variant": variant}
    started = time.perf_counter()

    tracing.new_run(f"room-{seed}-{trial}-{variant}-{run_id}")
    with tracing.agent_span(GOAL, {**common, "gen_ai.request.model": model.MODEL, "room.shortest": best}) as agent:
        for turn in range(1, max_calls + 1):
            with tracing.chat_span(model.MODEL, SYSTEM, messages, TOOLS, {**common, "room.turn": turn}) as span:
                try:
                    reply = chat(messages, TOOLS, seed=trial, one_call="one_call" in fixes)
                except model.ModelError as e:
                    tracing.fail(span, "ModelError", str(e))
                    ended, last_reply = "model error", str(e)
                    break
                tracing.record_reply(span, reply)
            last_reply = reply["message"]["content"]
            for k in tokens:
                tokens[k] += reply["usage"][k]
            messages.append(reply["message"])
            calls = reply["message"].get("tool_calls") or []
            if not calls:
                if "keep_going" in fixes:
                    messages.append({"role": "user", "content": STILL_LOCKED})
                    continue
                ended = "stopped calling tools"
                break

            spent = reply["usage"]["input"] + reply["usage"]["output"]
            for i, call in enumerate(calls):
                name, raw = call["function"]["name"], call["function"]["arguments"]
                try:
                    args = json.loads(raw or "{}")
                except ValueError:
                    args = {}
                    if "one_call" in fixes:  # a cut-off call must not stay in the history: the server rejects it
                        call["function"]["arguments"] = "{}"
                before = distance(room, state)
                with tracing.tool_span(name, DESCRIPTIONS.get(name, ""), raw, {**common, "room.turn": turn}) as span:
                    out = act(room, state, name, args)
                    if "next_step" in fixes:
                        out = replace(out, text=out.text + next_step(room, state, name, args, out))
                    after = distance(room, out.state)
                    effect = effect_of(state, out, before, after, heard)
                    answer = out.text
                    if "notebook" in fixes and effect == "repeat":
                        todo = untried(room, state, heard)
                        answer += " You did this before and nothing has changed."
                        if todo:
                            answer += f" Not tried yet: {', '.join(todo)}."
                    span.set_attributes({
                        "gen_ai.tool.call.result": answer,
                        "room.steps_left_before": before,
                        "room.steps_left": after,
                        "room.effect": effect,
                        # tokens spent to ask for this call (calls in one reply share the bill). Not called 'tokens': Sentry scrubs that
                        "room.llm_spend": spent // len(calls),
                    })
                steps.append({"turn": turn, "tool": name, "args": raw, "result": answer, "effect": effect,
                              "steps_left": after, "tokens": spent // len(calls)})
                heard.add(out.text)
                state = out.state
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": answer})
                if state.escaped or len(steps) == max_steps:
                    break
            if state.escaped:
                ended = "escaped"
                break
            if len(steps) == max_steps:
                break

        wasted = [s for s in steps if s["effect"] in ("repeat", "refused")]
        result = {
            "seed": seed, "trial": trial, "variant": variant, "escaped": state.escaped, "ended": ended, "shortest": best,
            "steps_left": distance(room, state), "model_calls": turn, "tool_calls": len(steps),
            "wasted_calls": len(wasted), "wasted_tokens": sum(s["tokens"] for s in wasted),
            "tokens": tokens, "seconds": round(time.perf_counter() - started, 2), "steps": steps,
            "last_reply": last_reply, "trace_id": agent.trace_id,
        }
        agent.set_attributes({
            "gen_ai.output.messages": json.dumps([{"role": "assistant", "parts": [
                {"type": "text", "content": last_reply or f"({ended})"}]}]),
            "room.escaped": state.escaped, "room.ended": ended, "room.steps_left": result["steps_left"],
            "room.tool_calls": len(steps), "room.wasted_calls": len(wasted),
            "room.llm_spend_wasted": result["wasted_tokens"],
        })
        if not state.escaped:
            tracing.fail(agent, "not_escaped", f"{ended}, {result['steps_left']} steps from the door")
    return result
