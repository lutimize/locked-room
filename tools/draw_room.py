"""Draw two saved games of one room as bars: how many steps were left to the door after every tool call.

    python tools/draw_room.py --seed 215 --v1 2 --v4 1 --out docs/img/room215.svg
"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BG, TEXT, MUTED, GRID = "#191919", "#efefef", "#a8a8a8", "#333333"
COLOR = {"explore": "#338ced", "progress": "#00a888", "repeat": "#e76624", "refused": "#e76624"}
LEGEND = [("progress", "closer to the door"), ("explore", "new information"), ("refused", "wasted: repeated or refused")]
LEFT, SLOT, BAR, UNIT = 150, 23, 17, 26
FONT = "font-family=\"Segoe UI, Helvetica, Arial, sans-serif\""


def game(variant: str, trial: int, seed: int) -> dict:
    data = json.loads((ROOT / f"results/budget/{variant}_t{trial}.json").read_text(encoding="utf-8"))
    games = data if isinstance(data, list) else next(
        v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict) and "steps" in v[0])
    return next(g for g in games if g["seed"] == seed)


def text(x, y, value, size=22, fill=TEXT, weight=400, anchor="start"):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}">{value}</text>'


def panel(g: dict, base: int, note: str) -> list[str]:
    best = g["shortest"]
    out = [text(LEFT, base - best * UNIT - 54, g["variant"], 26, TEXT, 700),
           text(LEFT + 44, base - best * UNIT - 54, note, 24, MUTED)]
    for value in (0, best):
        y = base - value * UNIT
        out += [f'<line x1="{LEFT}" x2="{LEFT + 60 * SLOT}" y1="{y}" y2="{y}" stroke="{GRID}"/>',
                text(LEFT - 14, y + 7, value, 20, MUTED, anchor="end")]
    for i, step in enumerate(g["steps"]):
        x, h = LEFT + i * SLOT + (SLOT - BAR) / 2, step["steps_left"] * UNIT
        fill = COLOR[step["effect"]]
        if h:
            out.append(f'<path d="M{x} {base}V{base - h + 4}q0-4 4-4h{BAR - 8}q4 0 4 4V{base}z" fill="{fill}"/>')
        else:
            out.append(f'<circle cx="{x + BAR / 2}" cy="{base - 8}" r="8" fill="{fill}"/>')
            out.append(text(x + BAR + 14, base - 1, "door open", 22, TEXT, 600))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=215)
    ap.add_argument("--v1", type=int, default=2)
    ap.add_argument("--v4", type=int, default=1)
    ap.add_argument("--out", default="docs/img/room215.svg")
    a = ap.parse_args()
    one, four = game("v1", a.v1, a.seed), game("v4", a.v4, a.seed)
    made_up = sum("You see no" in s["result"] for s in one["steps"])
    body = [text(LEFT, 62, f"Room {a.seed}: steps left to the door after each tool call", 32, TEXT, 700)]
    x = LEFT
    for effect, label in LEGEND:
        body += [f'<rect x="{x}" y="90" width="18" height="18" rx="4" fill="{COLOR[effect]}"/>', text(x + 28, 106, label, 22, MUTED)]
        x += 62 + len(label) * 11.5
    body += panel(one, 430, f'{one["tool_calls"]} calls, {made_up} of them about things that are not in the room')
    body += panel(four, 730, f'{four["tool_calls"]} calls, and the door is open')
    for n in (1, 10, 20, 30, 40, 50, 60):
        body.append(text(LEFT + (n - .5) * SLOT, 766, n, 20, MUTED, anchor="middle"))
    body.append(text(LEFT + 60 * SLOT, 800, "tool call", 20, MUTED, anchor="end"))
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 830" width="1600" height="830" {FONT}>' \
          f'<rect width="1600" height="830" fill="{BG}"/>{"".join(body)}</svg>'
    path = ROOT / a.out
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(svg, encoding="utf-8")
    print(path, len(svg))


if __name__ == "__main__":
    main()