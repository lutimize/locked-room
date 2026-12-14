# Locked Room

**A small open-weight model is locked in a room. Every step it takes is a Sentry span that knows how far the door still is.**

Built for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02). Started on 14 December 2026.

An agent trace tells you which tools ran, how long they took and what they cost. It does not tell you whether a call
brought the agent any closer to its goal. In an escape room that question has an exact answer, so this project puts it
on the trace.

## How it works

- **The room** ([world.py](locked_room/world.py)) is plain code: a locked door, containers, covers, keys and codes, built from a
  seed. Every room can be solved.
- **The solver** ([solver.py](locked_room/solver.py)) finds, for any state, the smallest number of tool calls left until the
  door opens. The model never sees that number.
- **The agent** ([agent.py](locked_room/agent.py)) is a plain loop around six tools: `look_around`, `examine`, `open`, `take`,
  `use_key`, `enter_code`. It stops after 40 model calls.
- **The model** is [Ministral 3 3B Instruct](https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512-GGUF) (Apache-2.0,
  Q4_K_M), served by [llama.cpp](https://github.com/ggml-org/llama.cpp) on the CPU. No API key.

## What goes to Sentry

One room is one trace and one conversation, instrumented by hand with the Python SDK 3.1
([tracing.py](locked_room/tracing.py)), following the
[manual instrumentation guide](https://docs.sentry.io/platforms/python/agent-tracing/manual-instrumentation/).

```
invoke_agent Locked Room            room.escaped, room.steps_left, room.llm_spend_wasted
├── chat mistralai/ministral-3b-2512   messages, tool definitions, input / cached / output tokens
├── execute_tool examine               arguments, result, room.steps_left, room.effect, room.llm_spend
├── chat ...
└── ...
```

| Attribute on each tool span | Meaning |
| --- | --- |
| `room.steps_left` | Fewest tool calls left until the door opens, after this call |
| `room.effect` | `progress`: closer to the door. `explore`: new information. `repeat`: an answer it already had, and nothing moved. `refused`: the room said no |
| `room.llm_spend` | Tokens the model spent to ask for this call |

Summing `room.llm_spend` by `room.effect` shows what the tokens bought.

It was called `room.tokens_for_call` at first. With the default data scrubbing on, that attribute never arrived in Sentry,
and neither did `room.wasted_tokens`. After the rename the same numbers were there. The 300 games on rooms 101-130 were
played before the rename, so their token numbers come from the saved files.

**Privacy.** SDK 3.x collects more by default than 2.x did. This project turns off everything it does not need, replaces
the hostname, and strips `process.command_args`, which SDK 3.1.0 adds to every root span even with all integrations off.
Prompts and replies are sent, and they only describe an invented room. A test reads the raw envelopes and fails if the
hostname, the user name or a local path is in them.

## What the traces showed

Version 1 is an ordinary agent loop. None of its failures were planted.

| Version | Change | Reason found in the traces |
| --- | --- | --- |
| v2 | Answer the model when it stops to chat | It asked "What would you like to examine first?" and the loop took that as the end |
| v2 | One tool call per reply, and no cut-off call in the history | One reply held up to 19 calls, mostly the same one. The token limit cut the last one to `{`. That fragment stayed in the history, so the **next** request failed with HTTP 500 |
| v3 | Tool answers name the next step | "The tool box is closed but not locked." is true, and the model asked for it again and again. Wrong names such as "medicine cabinet lock" got a bare "You see no ..." |
| v4 | On a repeat, say what has not been tried yet | One run examined the same candle 34 times |

The answers added in v3 and v4 only use things in sight and the agent's own history. They never use the solver, and tests
check that they do not name hidden things.

### Results

**30 held-out rooms (seeds 101-130), 5 games each, 14 December 2026.** The rule was written down before the run: average
the five games of a room, count each room once, add no games, report whatever comes out. `steps closed` is how much of the
shortest path was covered. Both versions stop after 40 **model** calls.

| variant | escaped | quit talking | server error | call limit | tool calls | wasted calls | wasted tokens | tokens per escape |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v1 | 85/150 | 12 | 9 | 44 | 5,852 | 56% | 53% | 52,737 |
| v4 | 86/150 | 0 | 0 | 64 | 4,684 | 35% | 43% | 56,217 |

```
escaped: better in 9 rooms, worse in 10, same in 11; p = 1.000
steps left: better in 14 rooms, worse in 11, same in 5; p = 0.690
share of wasted calls: better in 20 rooms, worse in 10, same in 0; p = 0.099
```

**The fixes removed every crash and every early stop, and the agent does not escape more often.** An earlier run with one
game per room looked better for v4 (16 against 14). It was luck.

Looking at the traces afterwards showed one reason the two versions are hard to compare. v1 may ask for many tools in one
reply, so 40 model calls bought it up to 216 tool calls in one game. v4 makes one call per reply and can never make more
than 40. 10 of the 85 escapes of v1 needed more than 40 tool calls.

**The same number of moves for both: 30 new rooms (seeds 201-230), 5 games each, same day.** Because of that, a second
experiment was planned, again with its rule written down before the run: both versions stop after 60 tool calls (and 60
model calls), no room was used before, and the result is shown next to the first one whatever it is.

| variant | escaped | steps closed | quit talking | server error | call limit | tool calls | wasted calls | wasted tokens | tokens | tokens per escape |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v1 | 64/150 | 49% | 25 | 2 | 59 | 5,882 | 57% | 57% | 4,912,158 | 76,752 |
| v4 | **119/150** | 89% | 0 | 0 | 31 | 5,718 | 39% | 50% | 7,004,140 | 58,858 |

```
escaped: better in 20 rooms, worse in 4, same in 6; p = 0.002
steps left: better in 21 rooms, worse in 7, same in 2; p = 0.013
share of wasted calls: better in 20 rooms, worse in 10, same in 0; p = 0.099
```

**With the same number of moves, the fixed agent escapes almost twice as often.** v1 never opened 6 of the 30 rooms. v4
opened every room at least once. It is not free: v4 used 43% more tokens in total, because it asks the model again after
every single call. Per escape it used 23% fewer.

The two experiments answer different questions. With a limit on model calls, sending many tool calls in one reply is an
advantage and it hides the fixes. With a limit on moves, the fixes show. The second question came up only after the first
result was known, and the p-values are not corrected for testing three measures.

**20 development rooms (seeds 1-20)**, the ones the fixes were made on, so these numbers flatter the fixes:

| variant | escaped | steps closed | quit talking | server error | call limit | wasted calls | wasted tokens | tokens | tokens per escape |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v1 | 6/20 | 34% | 6 | 2 | 6 | 72% | 63% | 543,263 | 90,543 |
| v2 | 6/20 | 44% | 0 | 0 | 14 | 57% | 62% | 739,748 | 123,291 |
| v3 | 9/20 | 64% | 0 | 0 | 11 | 41% | 48% | 728,829 | 80,981 |
| v4 | 10/20 | 66% | 0 | 0 | 10 | 39% | 46% | 677,209 | 67,720 |

The saved runs are in [results](results). `python tools/paired.py A.json B.json` prints the room by room comparison.

## Run it

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt     # .venv/bin/python on Linux and macOS
.venv/Scripts/python -m pytest -q                           # no model and no Sentry account needed
```

Download a [llama.cpp build](https://github.com/ggml-org/llama.cpp/releases) (b13171 was used here) and
`Ministral-3-3B-Instruct-2512-Q4_K_M.gguf`, then:

```bash
llama-server -m Ministral-3-3B-Instruct-2512-Q4_K_M.gguf --host 127.0.0.1 --port 8097 -c 16384 -np 1 -t 8 --jinja
python run.py --seeds 4 --variant v4 --show                 # watch one room
python run.py --seeds 101-130 --variant v4 --save results/v4.json
python compare.py results/v1.json results/v4.json
```

[docs/index.html](docs/index.html) replays game 2 of 5 of the second experiment, call by call: 30 rooms, both versions. The
game was picked because room 215 in it is the example in the post. Open the file in a browser, or rebuild it:

```bash
python tools/build_replay.py results/budget/v1_t2.json results/budget/v4_t2.json --trial 2
```

Tracing is off until `SENTRY_DSN` is set, in the environment or in a local `.env` file (see `.env.example`). The agent
plays the same either way.

```bash
python tools/fake_sentry.py --port 8098 --out scratch/spans.jsonl      # a local stand-in, to see what would be sent
SENTRY_DSN=http://public@127.0.0.1:8098/1 python run.py --seeds 4
```

## Limits

- The same room does not always end the same way, even at temperature 0, so only rates over many rooms mean anything.
- This is one small model, and the rooms are short (7, 10 or 13 calls at best).
- Latency in the saved results was measured on a desktop that was busy with other work. Do not compare it between versions.

## AI use

The code, tests and this text were written with Claude Code (Claude Opus 5.5) and are reviewed by the author before
publication. The agent itself runs only the local open-weight model.

## Credits

[Sentry Python SDK](https://github.com/getsentry/sentry-python) (MIT), [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT),
[Ministral 3 3B Instruct 2512](https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512-GGUF) by Mistral AI (Apache-2.0).
Neither the model nor llama.cpp is included in this repository.
