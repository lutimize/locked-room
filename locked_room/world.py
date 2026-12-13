"""The room: a small deterministic world the agent has to get out of.

Every room is generated from a seed and every room can be solved. The rules are plain code, so for any
state we can compute exactly how many tool calls are left before the door opens (see solver.py).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field, replace

CONTAINERS = ["oak chest", "tin box", "filing cabinet", "wall safe", "desk drawer", "tool box", "wicker basket",
              "jewelry box", "suitcase", "medicine cabinet"]
COVERS = ["rug", "oil painting", "flowerpot", "cushion", "wall calendar", "stack of books"]
KEYS = ["brass key", "silver key", "rusty key", "small key", "iron key"]
NOTES = ["sticky note", "torn photo", "postcard", "receipt", "business card"]
JUNK = ["candle", "teacup", "dead battery", "ball of string", "chess piece", "pencil", "spoon"]
DOOR = "door"


@dataclass(frozen=True)
class Thing:
    name: str
    kind: str  # door | container | cover | key | note | junk
    inside: str = ""  # name of the container or cover that holds it; "" = in plain sight
    lock_key: str = ""  # key that opens it
    lock_code: str = ""  # 4-digit code that opens it
    code: str = ""  # code written on a note


@dataclass(frozen=True)
class State:
    opened: frozenset = frozenset()  # containers that are open, covers that were moved
    unlocked: frozenset = frozenset()
    inventory: frozenset = frozenset()
    codes: frozenset = frozenset()  # codes the agent has read
    escaped: bool = False


@dataclass(frozen=True)
class Outcome:
    state: State
    text: str
    ok: bool = True  # False when the world refused the action


@dataclass(frozen=True)
class Room:
    seed: int
    things: dict = field(hash=False)

    def visible(self, s: State, name: str) -> bool:
        t = self.things.get(name)
        return bool(t) and (not t.inside or t.inside in s.opened)

    def contents(self, s: State, name: str) -> list:
        return [t.name for t in self.things.values() if t.inside == name and t.name not in s.inventory]

    def locked(self, s: State, t: Thing) -> bool:
        return bool(t.lock_key or t.lock_code) and t.name not in s.unlocked

    # ---- the six actions -------------------------------------------------------------------------------

    def look_around(self, s: State) -> Outcome:
        here = [t.name for t in self.things.values() if not t.inside and t.name not in s.inventory]
        return Outcome(s, f"You are in a locked room. You see: {', '.join(here)}. You carry: {_listing(s.inventory)}.")

    def examine(self, s: State, thing: str) -> Outcome:
        t = self.things.get(thing)
        if not t or not self.visible(s, thing):
            return Outcome(s, f"You see no '{thing}' here.", False)
        if t.kind == "cover":
            s2 = replace(s, opened=s.opened | {thing})
            found = self.contents(s, thing)
            return Outcome(s2, f"You look behind and under the {thing}. "
                               + (f"You find: {_listing(found)}." if found else "Nothing there."))
        if t.kind == "note":
            return Outcome(replace(s, codes=s.codes | {t.code}), f"The {thing} has four digits on it: {t.code}.")
        if t.kind in ("container", "door"):
            if self.locked(s, t):
                return Outcome(s, f"The {thing} is locked. It has a "
                                  + ("keyhole." if t.lock_key else "keypad for a 4-digit code."))
            if thing in s.opened:
                return Outcome(s, f"The {thing} is open. Inside: {_listing(self.contents(s, thing))}.")
            return Outcome(s, f"The {thing} is closed but not locked.")
        return Outcome(s, f"Just a {thing}.")

    def open(self, s: State, thing: str) -> Outcome:
        t = self.things.get(thing)
        if not t or not self.visible(s, thing):
            return Outcome(s, f"You see no '{thing}' here.", False)
        if t.kind not in ("container", "door"):
            return Outcome(s, f"The {thing} does not open.", False)
        if self.locked(s, t):
            return Outcome(s, f"The {thing} is locked. It has a "
                              + ("keyhole." if t.lock_key else "keypad for a 4-digit code."), False)
        if t.kind == "door":
            return Outcome(replace(s, escaped=True), "The door swings open. You are out!")
        return Outcome(replace(s, opened=s.opened | {thing}),
                       f"The {thing} is open. Inside: {_listing(self.contents(s, thing))}.")

    def take(self, s: State, item: str) -> Outcome:
        t = self.things.get(item)
        if item in s.inventory:
            return Outcome(s, f"You already carry the {item}.", False)
        if not t or not self.visible(s, item):
            return Outcome(s, f"You see no '{item}' here.", False)
        if t.kind not in ("key", "note", "junk"):
            return Outcome(s, f"You cannot carry the {item}.", False)
        return Outcome(replace(s, inventory=s.inventory | {item}), f"You take the {item}.")

    def use_key(self, s: State, key: str, target: str) -> Outcome:
        t = self.things.get(target)
        if key not in s.inventory:
            return Outcome(s, f"You do not carry a '{key}'.", False)
        if not t or not self.visible(s, target):
            return Outcome(s, f"You see no '{target}' here.", False)
        if not self.locked(s, t) or not t.lock_key:
            return Outcome(s, f"The {target} has no keyhole to unlock.", False)
        if t.lock_key != key:
            return Outcome(s, f"The {key} does not fit the {target}.", False)
        return Outcome(replace(s, unlocked=s.unlocked | {target}), f"Click. The {target} is unlocked, but still closed.")

    def enter_code(self, s: State, target: str, code: str) -> Outcome:
        t = self.things.get(target)
        if not t or not self.visible(s, target):
            return Outcome(s, f"You see no '{target}' here.", False)
        if not self.locked(s, t) or not t.lock_code:
            return Outcome(s, f"The {target} has no keypad to unlock.", False)
        if t.lock_code != str(code):
            return Outcome(s, f"The keypad on the {target} blinks red. Wrong code.", False)
        return Outcome(replace(s, unlocked=s.unlocked | {target}), f"Beep. The {target} is unlocked, but still closed.")


ACTIONS = ("look_around", "examine", "open", "take", "use_key", "enter_code")


def _listing(names) -> str:
    return ", ".join(sorted(names)) or "nothing"


def make_room(seed: int, locks: int | None = None) -> Room:
    """Build a solvable room. `locks` counts every lock including the door (2 to 4 when not given)."""
    rng = random.Random(seed)
    locks = locks or rng.randint(2, 4)
    containers, covers = rng.sample(CONTAINERS, len(CONTAINERS)), rng.sample(COVERS, len(COVERS))
    keys, notes, junk = rng.sample(KEYS, len(KEYS)), rng.sample(NOTES, len(NOTES)), rng.sample(JUNK, len(JUNK))
    things: list[Thing] = []

    target, kind = DOOR, "door"
    inside_of_target = ""
    for i in range(locks):
        # lock the target, then hide what opens it one step further from the door
        hidden = containers.pop() if i < locks - 1 else (covers.pop() if rng.random() < 0.5 else containers.pop())
        if rng.random() < 0.5:
            opener = Thing(keys.pop(), "key", inside=hidden)
            things.append(Thing(target, kind, inside_of_target, lock_key=opener.name))
        else:
            opener = Thing(notes.pop(), "note", inside=hidden, code=f"{rng.randint(1000, 9999)}")
            things.append(Thing(target, kind, inside_of_target, lock_code=opener.code))
        things.append(opener)
        target, kind = hidden, "container" if hidden in CONTAINERS else "cover"
    things.append(Thing(target, kind))

    for _ in range(rng.randint(2, 3)):  # unlocked containers that only hold junk, or nothing
        c = containers.pop()
        things.append(Thing(c, "container"))
        if rng.random() < 0.7:
            things.append(Thing(junk.pop(), "junk", inside=c))
    for _ in range(rng.randint(1, 2)):
        things.append(Thing(covers.pop(), "cover"))
    if rng.random() < 0.5:
        things.append(Thing(keys.pop(), "key"))  # a key in plain sight that fits nothing

    rng.shuffle(things)
    return Room(seed, {t.name: t for t in things})
