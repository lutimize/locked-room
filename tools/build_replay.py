"""Build the replay page from saved runs: one HTML file, no server and no outside requests.

    python tools/build_replay.py results/v1.json results/v2.json results/v3.json results/v4.json

Every call is played again against the world. The build stops if a recorded distance to the door does not come out
the same, so the page cannot show a run that did not happen that way.
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from locked_room.agent import act  # noqa: E402
from locked_room.solver import distance  # noqa: E402
from locked_room.world import State, make_room  # noqa: E402


def parse(raw: str) -> dict:
    try:
        return json.loads(raw or "{}")
    except ValueError:
        return {}


def view(room, state: State) -> list:
    """What is in sight, as [name, where it is, status]. Things still hidden are left out."""
    out = []
    for name, t in room.things.items():
        if not room.visible(state, name):
            continue
        if name in state.inventory:
            status = "carried"
        elif t.kind in ("container", "door"):
            opened = name in state.opened or (t.kind == "door" and state.escaped)
            status = "open" if opened else "locked" if room.locked(state, t) else "closed"
        else:
            status = "moved" if name in state.opened else ""
        out.append([name, t.inside, status])
    return out


def replay(run: dict) -> dict:
    room, state = make_room(run["seed"]), State()
    views = [view(room, state)]
    steps = []
    for s in run["steps"]:
        args = parse(s["args"])
        state = act(room, state, s["tool"], args).state
        if distance(room, state) != s["steps_left"]:
            raise SystemExit(f"room {run['seed']} {run['variant']}: the recorded run does not replay")
        seen = view(room, state)
        steps.append([s["tool"], list(args.values()), s["result"], s["effect"], s["steps_left"], s["tokens"],
                      0 if seen == views[-1] else seen])  # 0 = same view as before
        if seen != views[-1]:
            views.append(seen)
    return {"room": run["seed"], "v": run["variant"], "out": run["escaped"], "ended": run["ended"],
            "best": run["shortest"], "start": views[0], "tokens": run["tokens"]["input"] + run["tokens"]["output"],
            "said": "" if run["escaped"] else run["last_reply"][:400], "steps": steps}


def build(paths: list, trial: int = 1) -> str:
    runs = [replay(r) for p in paths for r in json.loads(pathlib.Path(p).read_text(encoding="utf-8"))["runs"]
            if r["trial"] == trial]
    data = json.dumps(runs, separators=(",", ":"), ensure_ascii=False)
    for c in "<>&":  # safe inside a script element
        data = data.replace(c, f"\\u{ord(c):04x}")
    return (ROOT / "tools" / "replay.html").read_text(encoding="utf-8").replace("/*RUNS*/[]", data)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+")
    ap.add_argument("--trial", type=int, default=1, help="which game of each room to show")
    ap.add_argument("--out", default=str(ROOT / "docs" / "index.html"))
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(a.results, a.trial), encoding="utf-8", newline="\n")
    print(f"{out}  {out.stat().st_size / 1024:.0f} KB")
