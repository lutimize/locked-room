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
invoke_agent Locked Room            room.escaped, room.steps_left, room.wasted_tokens
├── chat mistralai/ministral-3b-2512   messages, tool definitions, input / cached / output tokens
├── execute_tool examine               arguments, result, room.steps_left, room.effect, room.tokens_for_call
├── chat ...
└── ...
```

| Attribute on each tool span | Meaning |
| --- | --- |
| `room.steps_left` | Fewest tool calls left until the door opens, after this call |
| `room.effect` | `progress`: closer to the door. `explore`: new information. `repeat`: an answer it already had, and nothing moved. `refused`: the room said no |
| `room.tokens_for_call` | Tokens the model spent to ask for this call |

Summing `room.tokens_for_call` by `room.effect` shows what the tokens bought.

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

<!-- RESULTS -->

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
python compare.py results/v1.json results/v2.json results/v3.json results/v4.json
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
