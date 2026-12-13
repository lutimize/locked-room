"""Compare two saved runs room by room: is the difference more than luck?

    python tools/paired.py results/v1.json results/v4.json

Exact two-sided sign test on the rooms where the two runs differ. No correction for testing several measures.
"""
import json
import math
import pathlib
import sys


def sign_test(better: int, worse: int) -> float:
    n, k = better + worse, min(better, worse)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0


MEASURES = {  # name: (value, +1 when higher is better)
    "escaped": (lambda r: int(r["escaped"]), 1),
    "steps left": (lambda r: r["steps_left"], -1),
    "share of wasted calls": (lambda r: r["wasted_calls"] / max(1, r["tool_calls"]), -1),
}

if __name__ == "__main__":
    a, b = ({(r["seed"], r["trial"]): r for r in json.loads(pathlib.Path(p).read_text(encoding="utf-8"))["runs"]}
            for p in sys.argv[1:3])
    for name, (value, sign) in MEASURES.items():
        diff = [sign * (value(b[k]) - value(a[k])) for k in sorted(a.keys() & b.keys())]
        up, down = sum(d > 0 for d in diff), sum(d < 0 for d in diff)
        print(f"{name}: better in {up} rooms, worse in {down}, same in {len(diff) - up - down}; "
              f"p = {sign_test(up, down):.3f}")
