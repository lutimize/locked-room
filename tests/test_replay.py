import json
import re

import pytest

from tools.build_replay import build


def saved(tmp_path, **change):
    step = {"turn": 1, "tool": "look_around", "args": "{}", "result": "</script><b>x", "effect": "explore",
            "steps_left": 7, "tokens": 10, **change}
    run = {"seed": 1, "trial": 1, "variant": "v1", "escaped": False, "ended": "call limit", "shortest": 7,
           "tokens": {"input": 9, "output": 1}, "last_reply": "", "steps": [step]}
    f = tmp_path / "r.json"
    f.write_text(json.dumps({"runs": [run]}), encoding="utf-8")
    return [f]


def test_page_holds_the_run_and_stays_inside_its_script(tmp_path):
    page = build(saved(tmp_path))
    assert page.count("</script>") == 1
    data = json.loads(re.search(r"const RUNS = (\[.*\]);", page).group(1))
    assert data[0]["room"] == 1 and data[0]["steps"][0][2] == "</script><b>x"


def test_a_run_that_does_not_replay_is_rejected(tmp_path):
    with pytest.raises(SystemExit):
        build(saved(tmp_path, steps_left=3))
