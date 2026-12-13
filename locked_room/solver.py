"""Exact distance to the exit.

`distance(room, state)` is the smallest number of tool calls that still separates the agent from the open door,
found by breadth-first search over the real rules. The agent never sees this number. It goes on the trace.
"""
from __future__ import annotations

from collections import deque

from .world import Room, State


def _moves(room: Room, s: State):
    for name, t in room.things.items():
        if not room.visible(s, name):
            continue
        if t.kind in ("cover", "note"):
            yield ("examine", {"thing": name}), room.examine(s, name)
        if t.kind in ("container", "door"):
            if room.locked(s, t):
                if t.lock_key and t.lock_key in s.inventory:
                    yield ("use_key", {"key": t.lock_key, "target": name}), room.use_key(s, t.lock_key, name)
                if t.lock_code and t.lock_code in s.codes:
                    yield ("enter_code", {"target": name, "code": t.lock_code}), room.enter_code(s, name, t.lock_code)
            elif name not in s.opened:
                yield ("open", {"thing": name}), room.open(s, name)
        if t.kind == "key" and name not in s.inventory:
            yield ("take", {"item": name}), room.take(s, name)


def solve(room: Room, start: State = State()) -> list | None:
    """Shortest list of (tool, arguments) from `start` to the open door, or None if there is none."""
    if start.escaped:
        return []
    queue, seen = deque([(start, ())]), {start}
    while queue:
        s, path = queue.popleft()
        for call, out in _moves(room, s):
            if out.state in seen:
                continue
            if out.state.escaped:
                return [*path, call]
            seen.add(out.state)
            queue.append((out.state, (*path, call)))
    return None


def distance(room: Room, s: State) -> int:
    path = solve(room, s)
    return -1 if path is None else len(path)
