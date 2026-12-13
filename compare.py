"""Print a Markdown table that compares saved runs.

    python compare.py results/v1.json results/v2.json results/v3.json results/v4.json

Every number comes from the files. `steps closed` is how much of the shortest path the run covered, so a run
that stopped one step from the door is not counted the same as one that never moved.
"""
import json
import pathlib
import sys


def row(path: str) -> list:
    runs = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))["runs"]
    n, tool_calls = len(runs), sum(r["tool_calls"] for r in runs)
    tokens = sum(r["tokens"]["input"] + r["tokens"]["output"] for r in runs)
    escaped = sum(r["escaped"] for r in runs)
    closed = sum(r["shortest"] - r["steps_left"] for r in runs) / sum(r["shortest"] for r in runs)
    ended = {k: sum(r["ended"] == k for r in runs) for k in ("stopped calling tools", "model error", "call limit")}
    return [runs[0]["variant"], f"{escaped}/{n}", f"{closed:.0%}", str(ended["stopped calling tools"]),
            str(ended["model error"]), str(ended["call limit"]),
            f"{sum(r['wasted_calls'] for r in runs) / tool_calls:.0%}",
            f"{sum(r['wasted_tokens'] for r in runs) / tokens:.0%}",
            f"{tokens:,}", f"{tokens // escaped:,}" if escaped else "-"]


HEAD = ["variant", "escaped", "steps closed", "quit talking", "server error", "call limit", "wasted calls",
        "wasted tokens", "tokens", "tokens per escape"]

if __name__ == "__main__":
    print("| " + " | ".join(HEAD) + " |\n|" + " --- |" * len(HEAD))
    for p in sys.argv[1:]:
        print("| " + " | ".join(row(p)) + " |")
