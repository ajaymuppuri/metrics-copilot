"""A stand-in for the `claude` command line, and the events it prints.

The events' shapes are those Claude Code 2.1.358 printed with `--output-format stream-json
--include-partial-messages` against a stand-in for the API, cut to the fields the harness reads.

Run as a script (the `fake_claude` fixture puts it on the PATH as `claude`), it records each call
and prints what the test scripted in its folder, `FAKE_CLAUDE`: `replies.json`, a list of events
per call, of which the last repeats, or `behaviour.py`, whose `events(args, prompt)` gives them.
"""

import json
import os
import runpy
import sys
import time
from pathlib import Path

STATUS = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"}


def option(args, name):
    return args[args.index(name) + 1] if name in args else None


def init(args, tools=(), source="none", status="connected"):
    """The first event, with the servers of `--mcp-config` as connected as `status` says."""
    servers = json.loads(option(args, "--mcp-config") or "{}").get("mcpServers", {})
    own = ["StructuredOutput"] if "--json-schema" in args else []
    return {
        "type": "system",
        "subtype": "init",
        "apiKeySource": source,
        "mcp_servers": [{"name": name, "status": status} for name in servers],
        "tools": [f"mcp__data__{tool}" for tool in tools] + own,
    }


def text(words):
    return {"type": "text", "text": words}


def use(name, tool_input, call_id="toolu_1"):
    return {"type": "tool_use", "id": call_id, "name": f"mcp__data__{name}", "input": tool_input}


def _stream(event):
    return {"type": "stream_event", "event": event, "parent_tool_use_id": None}


def request(*content, stop="end_turn", usage=None):
    """The events of one model request."""
    usage = {"input_tokens": 1, "output_tokens": 1} | (usage or {})
    # Each block comes with the count of the request's start, the output's still to come.
    first = usage | {"output_tokens": 1}
    return [
        _stream({"type": "message_start", "message": {"id": "msg", "usage": first}}),
        *(
            {
                "type": "assistant",
                "message": {"model": "claude-sonnet-5-6", "content": [block], "usage": first},
                "parent_tool_use_id": None,
            }
            for block in content
        ),
        _stream(
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop},
                "usage": {"output_tokens": usage["output_tokens"]},
            }
        ),
        _stream({"type": "message_stop"}),
    ]


def agent_request(message_id, *content, agent, call_id, usage=None):
    """The events of one request of an agent, with `--forward-subagent-text`: no stream events, and
    a first count of the output tokens. `call_id` is the main conversation's call that started it.
    """
    usage = {"input_tokens": 1} | (usage or {}) | {"output_tokens": 1}
    message = {"id": message_id, "model": "claude-sonnet-5-6", "usage": usage}
    return [
        {
            "type": "assistant",
            "message": message | {"content": [block]},
            "parent_tool_use_id": call_id,
            "subagent_type": agent,
        }
        for block in content
    ]


def tool_result(call_id, content, error=None):
    """`error` is the event's `mcp_error_source`, or "no_such_tool" for a call of no server."""
    block = {"type": "tool_result", "tool_use_id": call_id, "content": content}
    meta = {"id": call_id}
    if error:
        block["is_error"] = True
        if error != "no_such_tool":
            meta["mcp_error_source"] = error
    return {
        "type": "user",
        "message": {"role": "user", "content": [block]},
        "parent_tool_use_id": None,
        "tool_result_meta": [meta],
    }


def model_usage(input=0, output=0, cache_read=0, cache_write=0, cache_write_1h=0):
    """The result's `modelUsage`, which counts the agents too."""
    counts = {"inputTokens": input, "outputTokens": output, "cacheReadInputTokens": cache_read}
    counts |= {"cacheCreationInputTokens": cache_write}
    counts |= {"cacheCreationEphemeral1hInputTokens": cache_write_1h}
    return {"claude-sonnet-5-6": counts}


def result(subtype="success", **fields):
    done = {"type": "result", "subtype": subtype, "is_error": subtype != "success"}
    return done | {"stop_reason": "end_turn", "total_cost_usd": 0.003} | fields


def feedback(reason):
    """What Claude is told when a `Stop` hook sends its answer back."""
    message = {"role": "user", "content": [text(f"Stop hook feedback:\n{reason}")]}
    return {"type": "user", "message": message, "isSynthetic": True, "parent_tool_use_id": None}


def rate_limit(status="rejected", **info):
    return {"type": "rate_limit_event", "rate_limit_info": {"status": status} | info}


def main(args):
    folder = Path(os.environ["FAKE_CLAUDE"])
    if args[-2:] == ["auth", "status"]:
        status = folder / "status.json"
        print(status.read_text() if status.exists() else json.dumps(STATUS))
        return
    prompt = sys.stdin.read()
    log = folder / "calls.jsonl"
    number = len(log.read_text().splitlines()) if log.exists() else 0
    call = {"args": args, "prompt": prompt, "env": dict(os.environ), "cwd": os.getcwd()}
    call["files"] = os.listdir()
    with log.open("a") as file:
        file.write(json.dumps(call) + "\n")
    if (folder / "behaviour.py").exists():
        events = runpy.run_path(str(folder / "behaviour.py"))["events"](args, prompt)
    else:
        replies = json.loads((folder / "replies.json").read_text())
        events = [init(args), *replies[min(number, len(replies) - 1)]]
        # A reply may hold its own `init`, which replaces this one.
        if any(isinstance(e, dict) and e.get("subtype") == "init" for e in events[1:]):
            events = events[1:]
    for event in events:
        if isinstance(event, str):
            print(event, file=sys.stderr, flush=True)
        elif "sleep" in event:
            time.sleep(event["sleep"])
        else:
            print(json.dumps(event), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
