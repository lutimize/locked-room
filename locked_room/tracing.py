"""Sentry Agent Tracing for the locked room, written by hand against the Python SDK 3.x conventions.

Docs: https://docs.sentry.io/platforms/python/agent-tracing/manual-instrumentation/
Without SENTRY_DSN nothing is initialised and every span below is a no-op, so the agent runs the same offline.
"""
from __future__ import annotations

import json
import os

import sentry_sdk
import sentry_sdk.ai
import sentry_sdk.traces
from sentry_sdk.integrations.atexit import AtexitIntegration

AGENT = "Locked Room"


def _strip_command_line(span: dict, hint: dict) -> dict:
    # SDK 3.1 puts sys.argv on every root span, whatever data_collection says. It can hold local paths.
    span["attributes"].pop("process.command_args", None)
    return span


def init(release: str, **overrides) -> bool:
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn and "transport" not in overrides:
        return False
    options = dict(
        dsn=dsn or None,
        release=release,
        environment=os.environ.get("SENTRY_ENVIRONMENT", "local"),
        traces_sample_rate=1.0,
        # SDK 3.x collects more by default than 2.x did. This process only has to send the spans made here.
        server_name="locked-room",  # the default is the machine's hostname
        default_integrations=False,  # no module list, excepthook or http client spans
        auto_enabling_integrations=False,
        integrations=[AtexitIntegration(callback=lambda pending, timeout: None)],  # flush quietly on exit
        before_send_span=_strip_command_line,
        max_breadcrumbs=0,
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_headers": {"request": {"mode": "off"}},
            "http_bodies": [],
            "url_query_params": {"mode": "off"},
            "stack_frame_variables": False,
            "frame_context_lines": 0,
            "database_query_data": False,
            "queues": False,
            # prompts and replies only ever describe an invented room
            "gen_ai": {"inputs": True, "outputs": True},
        },
    )
    options.update(overrides)
    sentry_sdk.init(**options)
    return True


def new_run(conversation_id: str) -> None:
    """One room = one trace = one conversation."""
    sentry_sdk.traces.new_trace()
    sentry_sdk.ai.set_conversation_id(conversation_id)


def _span(operation: str, subject: str, attributes: dict):
    return sentry_sdk.traces.start_span(
        name=f"{operation} {subject}",
        attributes={"sentry.op": f"gen_ai.{operation}", "gen_ai.operation.name": operation,
                    "gen_ai.agent.name": AGENT, **attributes},
    )


def agent_span(goal: str, attributes: dict):
    return _span("invoke_agent", AGENT, {"gen_ai.input.messages": json.dumps([_message("user", goal)]), **attributes})


def chat_span(model: str, system: str, messages: list, tools: list, attributes: dict):
    return _span("chat", model, {
        "gen_ai.request.model": model,
        "gen_ai.provider.name": "llama.cpp",
        "gen_ai.system_instructions": system,
        "gen_ai.tool.definitions": json.dumps([t["function"] for t in tools]),
        "gen_ai.input.messages": json.dumps(otel_messages(messages)),
        **attributes,
    })


def record_reply(span, reply: dict) -> None:
    usage = reply["usage"]
    span.set_attributes({
        "gen_ai.response.model": reply["model"],
        "gen_ai.output.messages": json.dumps(otel_messages([reply["message"]])),
        "gen_ai.response.finish_reasons": json.dumps([reply["finish_reason"]]),
        "gen_ai.usage.input_tokens": usage["input"],
        "gen_ai.usage.cache_read.input_tokens": usage["cached"],
        "gen_ai.usage.output_tokens": usage["output"],
        "gen_ai.usage.total_tokens": usage["input"] + usage["output"],
    })


def tool_span(name: str, description: str, arguments: str, attributes: dict):
    return _span("execute_tool", name, {
        "gen_ai.tool.name": name,
        "gen_ai.tool.description": description,
        "gen_ai.tool.call.arguments": arguments,  # exactly what the model wrote
        **attributes,
    })


def fail(span, error_type: str, message: str) -> None:
    span.status = "error"
    span.set_attributes({"error.type": error_type, "sentry.status.message": message})


def flush(timeout: float = 10) -> None:
    sentry_sdk.flush(timeout=timeout)


def _message(role: str, text: str) -> dict:
    return {"role": role, "parts": [{"type": "text", "content": text}]}


def otel_messages(messages: list) -> list:
    """OpenAI-style chat messages -> the {role, parts} shape Sentry reads. System text goes elsewhere."""
    out = []
    for m in messages:
        if m["role"] == "system":
            continue
        if m["role"] == "tool":
            parts = [{"type": "tool_call_response", "id": m["tool_call_id"], "content": m["content"]}]
        else:
            parts = [{"type": "text", "content": m["content"]}] if m.get("content") else []
            parts += [{"type": "tool_call", "id": c["id"], "name": c["function"]["name"],
                       "arguments": c["function"]["arguments"]} for c in m.get("tool_calls") or []]
        out.append({"role": m["role"], "parts": parts})
    return out
