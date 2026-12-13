import pytest

from locked_room.agent import act, effect_of
from locked_room.solver import distance, solve
from locked_room.world import State, make_room


@pytest.mark.parametrize("seed", range(1, 301))
def test_every_room_opens_in_exactly_the_promised_number_of_calls(seed):
    room, state = make_room(seed), State()
    path = solve(room)
    assert path, "room cannot be solved"
    for left, (name, args) in zip(range(len(path), 0, -1), path):
        assert distance(room, state) == left
        out = act(room, state, name, args)
        assert out.ok, out.text
        state = out.state
    assert state.escaped and distance(room, state) == 0


def test_same_seed_same_room():
    assert make_room(7).things == make_room(7).things


def test_a_code_nobody_read_is_not_part_of_the_distance():
    """The solver may only type a code after the note was examined, like the agent."""
    for seed in range(1, 60):
        room = make_room(seed)
        read = set()
        for name, args in solve(room):
            if name == "examine" and room.things[args["thing"]].kind == "note":
                read.add(room.things[args["thing"]].code)
            if name == "enter_code":
                assert args["code"] in read


def test_world_refuses_bad_calls_instead_of_raising():
    room, s = make_room(1), State()
    for name, args in [("fly", {}), ("open", {}), ("open", {"thing": "moon"}), ("use_key", {"key": "x", "target": "door"}),
                       ("enter_code", {"target": "door", "code": 1234, "why": "?"})]:
        out = act(room, s, name, args)
        assert not out.ok and out.state == s


def test_effect_is_decided_by_the_world():
    room, s = make_room(1), State()
    name, args = solve(room)[0]
    out = act(room, s, name, args)
    assert effect_of(s, out, 7, 6, set()) == "progress"
    look = act(room, s, "look_around", {})
    assert effect_of(s, look, 7, 7, set()) == "explore"
    assert effect_of(s, look, 7, 7, {look.text}) == "repeat"
    nope = act(room, s, "open", {"thing": "moon"})
    assert effect_of(s, nope, 7, 7, set()) == "refused"
