"""Play rooms with the local model.

    python run.py --seeds 1-10                 play rooms 1 to 10 and print one line per room
    python run.py --seeds 4 --show             print every step of one room
    python run.py --seeds 101-130 --save results/v1.json
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import statistics
import uuid

from locked_room import tracing
from locked_room.agent import play

RELEASE = "locked-room@0.1.0"


def load_env(path: pathlib.Path) -> None:
    """KEY=value lines from a local .env file. Real environment variables win."""
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, eq, value = line.partition("=")
            if eq and not key.lstrip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def summary(runs: list) -> dict:
    tool_calls = sum(r["tool_calls"] for r in runs)
    total = sum(r["tokens"]["input"] + r["tokens"]["output"] for r in runs)
    return {
        "runs": len(runs),
        "escaped": sum(r["escaped"] for r in runs),
        "tool_calls": tool_calls,
        "wasted_calls": sum(r["wasted_calls"] for r in runs),
        "tokens": total,
        "wasted_tokens": sum(r["wasted_tokens"] for r in runs),
        "median_seconds": round(statistics.median(r["seconds"] for r in runs), 1),
        "ended": {e: sum(r["ended"] == e for r in runs) for e in sorted({r["ended"] for r in runs})},
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--seeds", default="1")
    p.add_argument("--variant", default="v1")
    p.add_argument("--trials", type=int, default=1, help="play every room this many times")
    p.add_argument("--first-trial", type=int, default=1, help="number of the first trial")
    p.add_argument("--max-calls", type=int, default=40, help="limit on model calls")
    p.add_argument("--max-steps", type=int, help="limit on tool calls (default: none)")
    p.add_argument("--save")
    p.add_argument("--show", action="store_true")
    a = p.parse_args()
    lo, _, hi = a.seeds.partition("-")
    load_env(pathlib.Path(__file__).with_name(".env"))
    traced = tracing.init(f"{RELEASE}+{a.variant}")
    run_id = uuid.uuid4().hex[:6]
    print(f"tracing: {'on' if traced else 'off (no SENTRY_DSN)'}  run {run_id}", flush=True)

    runs = []
    rooms = range(int(lo), int(hi or lo) + 1)
    for trial, seed in ((t, s) for t in range(a.first_trial, a.first_trial + a.trials) for s in rooms):
        r = play(seed, a.variant, trial, a.max_calls, run_id=run_id, max_steps=a.max_steps)
        runs.append(r)
        print(f"room {seed:>4}.{trial}  {'ESCAPED' if r['escaped'] else 'stuck  '}  calls {r['tool_calls']:>3} "
              f"(shortest {r['shortest']:>2})  wasted {r['wasted_calls']:>3}  steps left {r['steps_left']:>2}  "
              f"tokens {r['tokens']['input'] + r['tokens']['output']:>7}  {r['seconds']:>6}s  {r['ended']}", flush=True)
        if a.show:
            for s in r["steps"]:
                print(f"   {s['turn']:>2} [{s['effect']:<8}] left {s['steps_left']:>2}  {s['tool']}{s['args']} -> {s['result']}")
    print(json.dumps(summary(runs)))
    if a.save:
        path = pathlib.Path(a.save)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"summary": summary(runs), "runs": runs}, indent=1), encoding="utf-8")
    if traced:
        tracing.flush()


if __name__ == "__main__":
    main()
