"""The metered client: capped, cached provider calls behind one reservation formula.

Prices come from the table in :mod:`.pricing`.
Secret values and raw provider errors
never escape (of an error only its class, HTTP status, code and the head of the
provider's own message, key-like spans replaced: :func:`.errors.sanitize_provider_failure`);
SDK retries are disabled; every call goes through the ledger. A request the
provider refuses with an HTTP 4xx answer is not charged and its reservation is
released; any other failure keeps the full reservation.
"""

from __future__ import annotations

import asyncio
import base64
import math
import re
from array import array

from study_common.cutter_io import ContractError, canonical_json
from .anthropic_client import (
    CREDENTIAL_VARIABLE as ANTHROPIC_CREDENTIAL_VARIABLE,
    build_anthropic_request,
    create_anthropic_client,
    read_anthropic_text,
    read_anthropic_usage,
)
from study_common.llm.credentials import load_api_key
from study_common.llm.errors import BudgetExceeded, ProviderError, RequestAlreadyAttempted, provider_refused, sanitize_provider_failure
from study_common.llm.pricing import (
    EMBEDDING_MODELS,
    MODELS,
    PRICE_CHECKED,
    PRICE_SOURCE,
    dollars,
    embedding_reservation,
    generation_cost,
    generation_reservation,
    input_token_bound,
)

__all__ = ["BudgetExceeded", "MeteredClient", "ProviderError", "RequestAlreadyAttempted"]

DEFAULT_MODEL_ID = "gpt-6-luna"
RESPONSES_ENDPOINT = "/v1/responses"
CHAT_ENDPOINT = "/v1/chat/completions"  # the body the batch path (:mod:`.batch`) sends
DEFAULT_EMBEDDING_MODEL_ID = "text-embedding-3-small"
COST_STATUS = "computed from provider token usage; not provider billed dollars"
DEFAULT_MAX_OUTPUT_TOKENS_LIMIT = 2048  # the default limit; a study sets its own: MeteredClient(max_output_tokens_limit=...)
_SCHEMA_NAME = re.compile(r"[a-zA-Z0-9_-]{1,64}")


def check_response_format(value):
    """A Chat Completions ``response_format``: ``{"type": "json_object"}``, or ``{"type": "json_schema",
    "json_schema": {"name", "schema"[, "strict", "description"]}}`` with a name of 1 to 64 letters, digits, ``_``
    or ``-`` and a schema object. Only the shape is checked; the schema itself is the caller's."""
    kind = value.get("type") if isinstance(value, dict) else None
    if kind == "json_object" and set(value) == {"type"}:
        return
    spec = value.get("json_schema") if kind == "json_schema" and set(value) == {"type", "json_schema"} else None
    if (not isinstance(spec, dict) or not {"name", "schema"} <= set(spec) <= {"name", "schema", "strict", "description"}
            or not isinstance(spec["name"], str) or not _SCHEMA_NAME.fullmatch(spec["name"])
            or not isinstance(spec["schema"], dict) or ("strict" in spec and type(spec["strict"]) is not bool)
            or ("description" in spec and not isinstance(spec["description"], str))):
        raise ContractError("response_format must be json_object, or json_schema with a name and a schema object")


def _field(value, name, default=None):
    return value.get(name, default) if isinstance(value, dict) else getattr(value, name, default)


def _integer(value):
    return type(value) is int and value >= 0


def read_usage(response, price=None, *, embedding_price=None):
    """Validate provider usage and price it; embeddings when ``embedding_price`` is set."""
    usage = _field(response, "usage")
    embedding = embedding_price is not None
    input_tokens = _field(usage, "prompt_tokens" if embedding else "input_tokens")
    if not _integer(input_tokens):
        raise ProviderError("Provider did not return valid input usage; full reservation retained")
    if embedding:
        return {"input_tokens": input_tokens, "output_tokens": 0}, input_tokens * embedding_price.rate
    output_tokens = _field(usage, "output_tokens")
    cached_tokens = _field(_field(usage, "input_tokens_details"), "cached_tokens", 0)
    reasoning_tokens = _field(_field(usage, "output_tokens_details"), "reasoning_tokens", 0)
    if (not all(_integer(value) for value in (output_tokens, cached_tokens, reasoning_tokens))
            or cached_tokens > input_tokens or reasoning_tokens > output_tokens):
        raise ProviderError("Provider did not return valid complete usage; full reservation retained")
    cost = generation_cost(price, input_tokens, cached_tokens, output_tokens)
    return {"input_tokens": input_tokens, "cached_input_tokens": cached_tokens,
            "output_tokens": output_tokens, "reasoning_output_tokens": reasoning_tokens}, cost


def response_output_text(response):
    """``output_text`` of a Responses API answer: the SDK's property, or (a batch's raw JSON body) the same
    aggregation of the ``output_text`` parts of its ``message`` items."""
    if not isinstance(response, dict) or "output_text" in response:
        return _field(response, "output_text")
    texts = []
    for item in response.get("output") or []:
        if isinstance(item, dict) and item.get("type") == "message":
            for content in item.get("content") or []:
                if isinstance(content, dict) and content.get("type") == "output_text" and isinstance(content.get("text"), str):
                    texts.append(content["text"])
    return "".join(texts)


def openai_generation_status(response, usage, reasoning):
    """``(text, provider_response_status, status)`` of a Responses API answer whose usage was read."""
    text = response_output_text(response)
    response_status = _field(response, "status")
    status = "generated"
    if response_status != "completed" or not isinstance(text, str) or not text:
        status = "incomplete"
    # Reasoning tokens are expected exactly when a reasoning effort is configured.
    if (usage["reasoning_output_tokens"] != 0) != (reasoning != "none"):
        status = "unexpected_reasoning" if reasoning == "none" else "missing_reasoning"
    return text, response_status, status


def read_chat_usage(response, price):
    """Validate Chat Completions usage and price it, in the usage fields of :func:`read_usage`."""
    usage = _field(response, "usage")
    input_tokens, output_tokens = _field(usage, "prompt_tokens"), _field(usage, "completion_tokens")
    cached_tokens = _field(_field(usage, "prompt_tokens_details"), "cached_tokens", 0)
    reasoning_tokens = _field(_field(usage, "completion_tokens_details"), "reasoning_tokens", 0)
    cached_tokens, reasoning_tokens = cached_tokens or 0, reasoning_tokens or 0
    if (not all(_integer(value) for value in (input_tokens, output_tokens, cached_tokens, reasoning_tokens))
            or cached_tokens > input_tokens or reasoning_tokens > output_tokens):
        raise ProviderError("Provider did not return valid complete usage; full reservation retained")
    cost = generation_cost(price, input_tokens, cached_tokens, output_tokens)
    return {"input_tokens": input_tokens, "cached_input_tokens": cached_tokens,
            "output_tokens": output_tokens, "reasoning_output_tokens": reasoning_tokens}, cost


def chat_generation_status(response, usage, reasoning):
    """``(text, finish_reason, status)`` of a Chat Completions answer whose usage was read."""
    choices = _field(response, "choices") or []
    choice = choices[0] if choices else None
    message = _field(choice, "message")
    text, refusal, finish_reason = _field(message, "content"), _field(message, "refusal"), _field(choice, "finish_reason")
    status = "generated"
    if refusal:
        status = "refused"
    elif finish_reason != "stop" or not isinstance(text, str) or not text:
        status = "incomplete"
    if (usage["reasoning_output_tokens"] != 0) != (reasoning != "none"):
        status = "unexpected_reasoning" if reasoning == "none" else "missing_reasoning"
    return text, finish_reason, status


EMBEDDING_STAGE = "embedding"  # the ledger stage of synchronous embeddings unless the client's ``embedding_stage`` says otherwise
# How a synchronous embedding result keeps its vectors in the ledger: base64 of 32-bit
# floats, the provider's own precision, 8 KB per vector instead of 29 KB of JSON numbers (measured). A result read
# back gives ``vectors`` again, lists of floats as a fresh result; results kept as JSON lists still read.
STORED_VECTORS = "vectors_float32_base64"


def stored_embedding_result(result):
    """The ledger's copy of a synchronous embedding result: its vectors as :data:`STORED_VECTORS`."""
    stored = {key: value for key, value in result.items() if key != "vectors"}
    stored[STORED_VECTORS] = [base64.b64encode(array("f", vector).tobytes()).decode("ascii")
                              for vector in result["vectors"]]
    return stored


def embedding_result_from_ledger(result):
    """A synchronous embedding result read back from the ledger, with ``vectors`` (either way it was kept)."""
    if STORED_VECTORS in result:
        result = dict(result)
        result["vectors"] = [array("f", base64.b64decode(text)).tolist() for text in result.pop(STORED_VECTORS)]
    return result


class MeteredClient:
    def __init__(self, ledger, client=None, credential_file=None, timeout_seconds=45, attempt_label="",
                 model_id=DEFAULT_MODEL_ID, embedding_model_id=DEFAULT_EMBEDDING_MODEL_ID, reasoning="none",
                 endpoint=RESPONSES_ENDPOINT, max_output_tokens_limit=DEFAULT_MAX_OUTPUT_TOKENS_LIMIT):
        """``endpoint`` (OpenAI models): the Responses API (default) or Chat Completions, whose body the batch
        path (:mod:`.batch`) sends, so that a synchronous answer and a batch answer are the same request.
        ``max_output_tokens_limit``: the largest output cap a request may ask for (default
        :data:`DEFAULT_MAX_OUTPUT_TOKENS_LIMIT`); a study sets its own."""
        if type(max_output_tokens_limit) is not int or max_output_tokens_limit < 1:
            raise ContractError("max_output_tokens_limit must be a whole number of at least 1")
        self.max_output_tokens_limit = max_output_tokens_limit
        self.ledger = ledger
        self.client = client
        self.credential_file = credential_file
        if model_id not in MODELS:
            raise ContractError(f"Unpriced generation model {model_id!r}; add it to llm.pricing.MODELS first")
        self.price = MODELS[model_id]
        self.model_id = model_id
        if reasoning not in self.price.reasoning_efforts:
            raise ContractError(f"Reasoning effort {reasoning!r} is not configured for {model_id}")
        self.reasoning = reasoning
        if endpoint not in (RESPONSES_ENDPOINT, CHAT_ENDPOINT) or (endpoint == CHAT_ENDPOINT and self.anthropic):
            raise ContractError(f"Endpoint {endpoint!r} is not available for {model_id}")
        self.endpoint = endpoint
        if embedding_model_id not in EMBEDDING_MODELS:
            raise ContractError(f"Unpriced embedding model {embedding_model_id!r}")
        self.embedding_price = EMBEDDING_MODELS[embedding_model_id]
        self.embedding_model_id = embedding_model_id
        self.embedding_dimensions = self.embedding_price.dimensions
        if not isinstance(attempt_label, str) or (attempt_label and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}", attempt_label)):
            raise ContractError("An operator attempt label must be a short speaking label without spaces")
        self.attempt_label = attempt_label
        if not isinstance(timeout_seconds, (int, float)) or not 0 < timeout_seconds <= 60:
            raise ContractError("Provider timeout must be positive and at most 60 seconds")
        self.timeout_seconds = timeout_seconds

    def _label(self, attempt_label=None):
        """The client's operator label joined with one call's own (e.g. ``content-retry-1``)."""
        if attempt_label and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}", attempt_label):
            raise ContractError("An attempt label must be a short speaking label without spaces")
        return ".".join(label for label in (self.attempt_label, attempt_label) if label)

    def _cache_request(self, request, attempt_label=None):
        # A named, deliberate operator retry never removes the previous charge.
        # This local metadata is never transmitted to the provider.
        label = self._label(attempt_label)
        return request if not label else {"operator_attempt_label": label, "provider_request": request}

    def _settle_failure(self, reservation, error, what):
        """Record a failed call and raise its sanitized error: an HTTP 4xx answer (the provider refused the request
        before running it) releases the reservation; any other failure keeps it (the outcome is unknown)."""
        diagnostic = sanitize_provider_failure(error)
        if provider_refused(diagnostic):
            self.ledger.settle_not_processed(reservation["request_id"], diagnostic)
            raise ProviderError(f"Provider refused the {what} request before running it; not charged, reservation "
                                "released, automatic retry disabled", diagnostic) from None
        self.ledger.fail(reservation["request_id"], diagnostic)
        raise ProviderError(f"Provider {what} failed or usage was unavailable; full reservation retained and automatic "
                            "retry disabled", diagnostic) from None

    @property
    def anthropic(self):
        return self.price.interface == "anthropic_messages"

    @property
    def chat(self):
        return getattr(self, "endpoint", RESPONSES_ENDPOINT) == CHAT_ENDPOINT

    def _get_client(self):
        if self.client is None:
            if self.anthropic:
                key = load_api_key(self.credential_file, variable=ANTHROPIC_CREDENTIAL_VARIABLE)
                try:
                    self.client = create_anthropic_client(key, self.timeout_seconds)
                except Exception as error:
                    raise ProviderError("Anthropic client initialization failed", sanitize_provider_failure(error)) from None
                return self.client
            key = load_api_key(self.credential_file)
            try:
                from openai import OpenAI
                self.client = OpenAI(api_key=key, base_url="https://api.openai.com/v1", max_retries=0, timeout=self.timeout_seconds)
            except Exception as error:
                raise ProviderError("OpenAI client initialization failed", sanitize_provider_failure(error)) from None
        return self.client

    def _finish(self, reservation, value):
        if reservation["cache_hit"]:
            result = dict(reservation["result"])
            result["cache_hit"] = True
            result["incremental_token_priced_spend_usd"] = 0.0
        else:
            result = value
        result["budget"] = self.ledger.snapshot()
        return result

    def _result(self, status, attempt_label=None, **fields):
        return {"status": status, "origin": "provider", "cost_status": COST_STATUS,
                "price_source": self.price.price_source, "price_checked": self.price.price_checked,
                "operator_attempt_label": self._label(attempt_label), "cache_hit": False, **fields}

    def call_messages_sync(self, messages, *, validate_messages, stage="answer_generation", model_id=None,
                           reasoning=None, max_output_tokens=1024, temperature=None, attempt_label=None,
                           response_format=None):
        """One generation through the ledger. ``attempt_label`` names this call's attempt (a retry of a request
        that failed): the ledger keys it apart, the provider receives the identical request. ``response_format``:
        as in :meth:`build_messages_request`, so a synchronous answer and a batch answer stay the same request."""
        normalized, request, input_bound = self.build_messages_request(
            messages, validate_messages=validate_messages, model_id=model_id, reasoning=reasoning,
            max_output_tokens=max_output_tokens, temperature=temperature, response_format=response_format)
        reserve_cost = generation_reservation(self.price, input_bound, max_output_tokens)
        cache_request = self._cache_request(request, attempt_label)
        cached = self.ledger.cached(stage, cache_request)
        if cached:
            return self._finish(cached, None)
        client = self._get_client()  # Known local auth/import errors incur no charge.
        reservation = self.ledger.reserve(stage, cache_request, reserve_cost)
        if reservation["cache_hit"]:
            return self._finish(reservation, None)
        try:
            if self.anthropic:
                response = client.messages.create(**request)
                usage, cost = read_anthropic_usage(response, self.price)
            elif self.chat:
                response = client.chat.completions.create(**request)
                usage, cost = read_chat_usage(response, self.price)
            else:
                response = client.responses.create(**request)
                usage, cost = read_usage(response, self.price)
            if usage["output_tokens"] > max_output_tokens or usage["input_tokens"] > input_bound:
                self.ledger.record_bound_failure(reservation["request_id"], cost)
                raise ProviderError("Provider usage exceeded the configured token bound; full reservation retained")
            if self.anthropic:
                text, response_status, refused, refusal_category = read_anthropic_text(response)
                status = "generated"
                if refused:
                    status = "refused"
                elif response_status != "end_turn" or not text:
                    status = "incomplete"
                usage["refusal_category"] = refusal_category
            elif self.chat:
                text, response_status, status = chat_generation_status(response, usage, self.reasoning)
            else:
                text, response_status, status = openai_generation_status(response, usage, self.reasoning)
            result = self._result(status, attempt_label,
                                  interface="openai_chat_completions" if self.chat else self.price.interface,
                                  model_id=self.model_id,
                                  reasoning=self.reasoning, text=text, provider_response_status=response_status,
                                  usage=usage, token_priced_spend_usd=dollars(cost),
                                  incremental_token_priced_spend_usd=dollars(cost))
            self.ledger.succeed(reservation["request_id"], cost, result)
            return self._finish(reservation, result)
        except Exception as error:
            self._settle_failure(reservation, error, "generation")

    def build_messages_request(self, messages, *, validate_messages, model_id=None, reasoning=None,
                               max_output_tokens=1024, temperature=None, response_format=None):
        """``(normalized messages, provider request, input token bound)``: the checks and the request of one
        generation, shared by the synchronous path and the batch path (:mod:`.batch`). ``response_format``
        (Chat Completions only): the answer format the provider enforces, as the provider's own field
        (:func:`check_response_format`); the caller's object is sent as it is, its key order kept."""
        if model_id not in (None, self.model_id) or reasoning not in (None, self.reasoning):
            raise ContractError(f"This client is configured for {self.model_id} with reasoning effort {self.reasoning}")
        if type(max_output_tokens) is not int or not 1 <= max_output_tokens <= self.max_output_tokens_limit:
            raise ContractError(f"max_output_tokens must be between 1 and {self.max_output_tokens_limit}")
        if not callable(validate_messages) or not isinstance(messages, list) or not messages:
            raise ContractError("Final messages and an explicit evidence validator are required")
        normalized = []
        for message in messages:
            if (not isinstance(message, dict) or set(message) != {"role", "content"}
                    or message["role"] not in ("system", "developer", "user", "assistant")
                    or not isinstance(message["content"], str)):
                raise ContractError("Only plain-text messages without tools or extra fields are allowed")
            normalized.append(dict(message))
        # A callback must fail closed on frozen source text, ordering, citations,
        # hidden retrieval, references, and the complete final request budget.
        validate_messages(normalized)
        if self.anthropic:
            request = build_anthropic_request(normalized, self.model_id, self.reasoning, max_output_tokens)
        elif self.chat:
            # The batch body (model, messages, max_completion_tokens); the effort that keeps reasoning off.
            request = {"model": self.model_id, "messages": normalized, "max_completion_tokens": max_output_tokens,
                       "reasoning_effort": self.reasoning}
            if temperature is not None:
                raise ContractError("Chat Completions requests here omit the temperature, as the batch requests do")
        else:
            request = {"model": self.model_id, "input": normalized, "reasoning": {"effort": self.reasoning},
                       "max_output_tokens": max_output_tokens, "store": False, "service_tier": "default"}
            # Sent only when set, so requests (and their cache keys) without a temperature are unchanged.
            if temperature is not None:
                if self.anthropic or not isinstance(temperature, (int, float)) or not 0 <= temperature <= 2:
                    raise ContractError("temperature must lie between 0 and 2 (OpenAI Responses interface only)")
                request["temperature"] = temperature
        # Sent only when set, so requests (and their ledger keys) without an answer format are unchanged.
        if response_format is not None:
            if not self.chat:
                raise ContractError("An answer format (response_format) is sent with Chat Completions requests only")
            check_response_format(response_format)
            request["response_format"] = response_format
        input_bound = input_token_bound(len(canonical_json(normalized).encode("utf-8")), len(normalized))
        return normalized, request, input_bound

    async def call_messages(self, messages, **kwargs):
        return await asyncio.to_thread(self.call_messages_sync, messages, **kwargs)

    def _create_embeddings(self, client, request, limiter):
        """The provider call; with a rate limiter (:mod:`.parallel_embeddings`) through the SDK's raw response, so
        the limiter learns the rate-limit numbers of the answer, or of the refusal, and nothing else of its headers."""
        raw = getattr(getattr(client.embeddings, "with_raw_response", None), "create", None) if limiter else None
        if raw is None:
            return client.embeddings.create(**request)
        try:
            answer = raw(**request)
        except Exception as error:
            limiter.observe(getattr(getattr(error, "response", None), "headers", None), ok=False)
            raise
        limiter.observe(answer.headers)
        return answer.parse()

    def embed_texts_sync(self, texts, attempt_label=None):
        """One embedding request through the ledger. ``attempt_label`` names a retry of a request that failed (the
        ledger keys it apart; the provider receives the identical request). A ``rate_limiter`` attribute (set by
        :func:`.parallel_embeddings.embed_chunks_in_parallel`) paces the call before its reservation."""
        if not isinstance(texts, list) or not texts or any(not isinstance(text, str) or not text for text in texts):
            raise ContractError("Embeddings require a nonempty list of nonempty exact texts")
        request = {"model": self.embedding_model_id, "input": list(texts), "dimensions": self.embedding_dimensions,
                   "encoding_format": "float"}
        input_bytes = sum(len(text.encode("utf-8")) for text in texts)
        input_bound = sum(input_token_bound(len(text.encode("utf-8")), 1) for text in texts)
        reserve_cost = embedding_reservation(self.embedding_price, input_bound)
        cache_request = self._cache_request(request, attempt_label)
        stage = getattr(self, "embedding_stage", EMBEDDING_STAGE)  # a caller may name its own ledger stage
        cached = self.ledger.cached(stage, cache_request)
        if cached:
            return embedding_result_from_ledger(self._finish(cached, None))
        client = self._get_client()
        limiter = getattr(self, "rate_limiter", None)
        if limiter is not None:
            limiter.wait(input_bytes)  # before the reservation: a stopped stage leaves nothing reserved
        reservation = self.ledger.reserve(stage, cache_request, reserve_cost)
        if reservation["cache_hit"]:
            return embedding_result_from_ledger(self._finish(reservation, None))
        try:
            response = self._create_embeddings(client, request, limiter)
            usage, cost = read_usage(response, embedding_price=self.embedding_price)
            if usage["input_tokens"] > input_bound:
                self.ledger.record_bound_failure(reservation["request_id"], cost)
                raise ProviderError("Provider embedding usage exceeded the conservative bound")
            rows = _field(response, "data")
            if not isinstance(rows, list) or len(rows) != len(texts):
                raise ProviderError("Provider did not return every embedding")
            vectors = [None] * len(texts)
            for row in rows:
                index, vector = _field(row, "index"), _field(row, "embedding")
                if (type(index) is not int or not 0 <= index < len(texts) or vectors[index] is not None
                        or not isinstance(vector, list) or len(vector) != self.embedding_dimensions
                        or any(type(value) not in (int, float) or not math.isfinite(value) for value in vector)):
                    raise ProviderError("Provider returned invalid embedding coordinates or dimensions")
                vectors[index] = vector
            result = self._result("embedded", attempt_label, interface="openai_embeddings", model_id=self.embedding_model_id,
                                  dimensions=self.embedding_dimensions, vectors=vectors, usage=usage,
                                  token_priced_spend_usd=dollars(cost), incremental_token_priced_spend_usd=dollars(cost))
            self.ledger.succeed(reservation["request_id"], cost, stored_embedding_result(result))
            return self._finish(reservation, result)
        except Exception as error:
            self._settle_failure(reservation, error, "embedding")

    async def embed_texts(self, texts):
        return await asyncio.to_thread(self.embed_texts_sync, texts)


# Alias for callers and tests that use the name LunaProvider.
LunaProvider = MeteredClient
