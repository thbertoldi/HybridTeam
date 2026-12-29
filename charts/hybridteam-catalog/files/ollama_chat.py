"""Shared request options and completion checks for native Ollama chat."""

import json
import math

MAX_RESPONSE_BYTES = 1024 * 1024


def chat_options(options):
    """Keep provider capacity defaults unless the bound ModelConfig overrides them."""
    if not isinstance(options, dict):
        raise TypeError("Invalid Ollama options.")
    # Forward only generation settings. Client options must not reconfigure the runner.
    selected = {"temperature": 0}
    for name in ("num_ctx", "num_predict", "seed", "temperature"):
        if name not in options:
            continue
        value = options[name]
        if name == "temperature":
            valid = type(value) in (int, float) and 0 <= value < math.inf
        elif name == "seed":
            valid = type(value) is int
        else:
            valid = type(value) is int and (value > 0 or (name == "num_predict" and value in (-1, -2)))
        if not valid:
            raise ValueError(f"Invalid Ollama {name}.")
        selected[name] = value
    return selected


def read_chat(response, model, *, allow_tools=False):
    """Reject partial output before parsing an artifact, a brief or a tool choice."""
    data = response.read(MAX_RESPONSE_BYTES + 1)
    if len(data) > MAX_RESPONSE_BYTES:
        raise ValueError("The Ollama response exceeded the read budget.")
    result = json.loads(data)
    if (not isinstance(result, dict) or result.get("model") != model or result.get("error")
            or result.get("done") is not True or result.get("truncated")):
        raise ValueError("The bound Ollama model did not complete this inference.")
    message = result.get("message")
    if not isinstance(message, dict) or message.get("role") != "assistant":
        raise ValueError("The model response has an unexpected role.")
    tools = message.get("tool_calls")
    if tools and not allow_tools:
        raise ValueError("The model requested a tool operation.")
    # Some Ollama versions omit done_reason. A length stop can still have done=true.
    for key in ("done_reason", "finish_reason"):
        reason = result.get(key)
        if reason not in (None, "", "stop") and not (reason == "tool_calls" and tools):
            raise ValueError("The provider returned a truncated or incomplete response.")
    if not tools and not (isinstance(message.get("content"), str) and message["content"].strip()):
        raise ValueError("The provider returned no content.")
    return result
