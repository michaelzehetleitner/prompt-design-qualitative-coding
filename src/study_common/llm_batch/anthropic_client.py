"""The Anthropic Messages interface of the metered client (Claude Opus 5.5 at effort high).

Only the request shape, the usage reading and the client construction live
here; reservation, caching, ledger and validation stay in
:class:`.client.MeteredClient`. The request follows the
Claude API documentation: thinking is always on for Claude Opus 5.5
(no ``thinking`` parameter), depth is set with ``output_config.effort``, the
system/developer messages become the top-level ``system`` text, and sampling
parameters are never sent. Server-side refusal fallbacks are deliberately
not enabled: a benchmark condition must not silently answer with another
model; a refusal is recorded as a refused call, never as an answer.
"""

from __future__ import annotations

from study_common.llm.errors import ProviderError

CREDENTIAL_VARIABLE = "ANTHROPIC_API_KEY"


def build_anthropic_request(messages, model_id, effort, max_output_tokens):
    """System/developer messages -> ``system``; the rest -> ``messages`` (plain text, no tools)."""
    system = [message["content"] for message in messages if message["role"] in ("system", "developer")]
    turns = [{"role": message["role"], "content": message["content"]} for message in messages
             if message["role"] not in ("system", "developer")]
    if not turns or turns[0]["role"] != "user":
        raise ProviderError("Anthropic requests need a leading user message after any system text")
    request = {"model": model_id, "max_tokens": max_output_tokens, "messages": turns,
               "output_config": {"effort": effort}}
    if system:
        request["system"] = "\n\n".join(system)
    return request


def create_anthropic_client(api_key, timeout_seconds):
    from anthropic import Anthropic
    return Anthropic(api_key=api_key, max_retries=0, timeout=timeout_seconds)


def _field(value, name, default=None):
    return value.get(name, default) if isinstance(value, dict) else getattr(value, name, default)


def _integer(value):
    return type(value) is int and value >= 0


def read_anthropic_usage(response, price):
    """Validate Claude usage and price it; cache reads at the cached-input rate."""
    from study_common.llm.pricing import generation_cost
    usage = _field(response, "usage")
    input_tokens = _field(usage, "input_tokens")
    output_tokens = _field(usage, "output_tokens")
    cached_tokens = _field(usage, "cache_read_input_tokens", 0) or 0
    cache_written = _field(usage, "cache_creation_input_tokens", 0) or 0
    if not all(_integer(value) for value in (input_tokens, output_tokens, cached_tokens, cache_written)):
        raise ProviderError("Provider did not return valid complete usage; full reservation retained")
    # Claude reports uncached, cache-read and cache-written input separately; the ledger's formula takes the total.
    total_input = input_tokens + cached_tokens + cache_written
    cost = generation_cost(price, total_input, cached_tokens, output_tokens)
    return {"input_tokens": total_input, "cached_input_tokens": cached_tokens, "output_tokens": output_tokens,
            "reasoning_output_tokens": 0, "cache_written_input_tokens": cache_written}, cost


def read_anthropic_text(response):
    """The concatenated text blocks, the stop reason and whether the call was refused."""
    blocks = _field(response, "content") or []
    text = "".join(_field(block, "text") or "" for block in blocks if _field(block, "type") == "text")
    stop_reason = _field(response, "stop_reason")
    refused = stop_reason == "refusal"
    details = _field(response, "stop_details")
    return text, stop_reason, refused, (_field(details, "category") if refused and details is not None else None)
