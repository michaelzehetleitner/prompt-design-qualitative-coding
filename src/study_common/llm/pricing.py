"""Published token prices and the single spend-reservation formula.

Prices are Standard USD per token, in nanodollars, checked on PRICE_CHECKED at
PRICE_SOURCE. Computed token prices are not provider invoices. A reservation
uses UTF-8 bytes as a conservative token bound, 4096 extra tokens per input
item, the configured output cap, and a further 10% monetary safety margin.
Every paid path (generation, embeddings) reserves through these functions.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

NANODOLLARS_PER_USD = 1_000_000_000
PRICE_SOURCE = "https://developers.openai.com/api/docs/pricing"
PRICE_CHECKED = "2026-10-21"
PROTOCOL_OVERHEAD_TOKENS_PER_ITEM = 4096
SAFETY_MARGIN_NUMERATOR, SAFETY_MARGIN_DENOMINATOR = 11, 10


@dataclass(frozen=True)
class GenerationPrice:
    model_id: str
    input_rate: int  # nanodollars per input token
    cached_input_rate: int
    output_rate: int
    interface: str = "openai_responses"
    reasoning_efforts: tuple = ("none",)
    price_checked: str = PRICE_CHECKED
    price_source: str = PRICE_SOURCE


@dataclass(frozen=True)
class EmbeddingPrice:
    model_id: str
    dimensions: int
    rate: int  # nanodollars per input token


ANTHROPIC_PRICE_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"
# gpt-6-luna: the fixed model of the three foreign procedures (reasoning effort none).
# gpt-6.1-sol and claude-opus-5-5 at effort high: further models with an adapter and prices, not used by the
# three procedures. Standard-tier prices.
MODELS = {
    "gpt-6-luna": GenerationPrice("gpt-6-luna", input_rate=100, cached_input_rate=10, output_rate=500),
    "gpt-6.1-sol": GenerationPrice("gpt-6.1-sol", input_rate=2_000, cached_input_rate=100, output_rate=10_000,
                                   reasoning_efforts=("none", "low", "medium", "high"), price_checked="2026-10-25"),
    "claude-opus-5-5": GenerationPrice("claude-opus-5-5", input_rate=4_000, cached_input_rate=200, output_rate=20_000,
                                       interface="anthropic_messages", reasoning_efforts=("low", "medium", "high", "xhigh", "max"),
                                       price_checked="2026-10-25", price_source=ANTHROPIC_PRICE_SOURCE),
}
EMBEDDING_MODELS = {
    "text-embedding-3-small": EmbeddingPrice("text-embedding-3-small", 1536, 20),
    "text-embedding-3-large": EmbeddingPrice("text-embedding-3-large", 3072, 130),
}


# OpenAI's Batch API charges half the Standard rates (input, cached input and output alike). Sources, checked on
# BATCH_PRICE_CHECKED: the Batch API guide ("Batch costs 50% less than synchronous APIs") and the pricing page's Batch
# tab, whose gpt-6-luna row reads $0.05 input, $0.005 cached input, $0.25 output per million tokens (Standard: $0.10,
# $0.01, $0.50). :func:`batch_price` derives the batch rates; a test checks them against that row.
BATCH_PRICE_NUMERATOR, BATCH_PRICE_DENOMINATOR = 1, 2
BATCH_PRICE_CHECKED = "2026-11-12"
BATCH_PRICE_SOURCE = ("https://developers.openai.com/api/docs/guides/batch (50% less than synchronous); "
                      "https://developers.openai.com/api/docs/pricing (Batch tab)")


def batch_price(price: GenerationPrice) -> GenerationPrice:
    """The Batch API rates of an OpenAI Responses model: :data:`BATCH_PRICE_NUMERATOR`/:data:`BATCH_PRICE_DENOMINATOR` of Standard."""
    if price.interface != "openai_responses":
        raise ValueError(f"{price.model_id} is not an OpenAI Responses model; the batch path is OpenAI's Batch API only")

    def discounted(rate):
        value, remainder = divmod(rate * BATCH_PRICE_NUMERATOR, BATCH_PRICE_DENOMINATOR)
        if remainder:
            raise ValueError(f"{price.model_id}: a batch rate is not a whole number of nanodollars per token")
        return value

    return GenerationPrice(price.model_id, discounted(price.input_rate), discounted(price.cached_input_rate),
                           discounted(price.output_rate), interface="openai_batch",
                           reasoning_efforts=price.reasoning_efforts, price_checked=BATCH_PRICE_CHECKED,
                           price_source=BATCH_PRICE_SOURCE)


def dollars(nanodollars: int) -> float:
    return nanodollars / NANODOLLARS_PER_USD


def input_token_bound(utf8_bytes: int, items: int) -> int:
    """Bytes exceed tokens; one protocol allowance per input item."""
    return utf8_bytes + PROTOCOL_OVERHEAD_TOKENS_PER_ITEM * items


def _with_margin(nanodollars: float) -> int:
    return math.ceil(nanodollars * SAFETY_MARGIN_NUMERATOR / SAFETY_MARGIN_DENOMINATOR)


def generation_reservation(price: GenerationPrice, input_bound: int, max_output_tokens: int) -> int:
    """Maximum nanodollars one generation call may cost under the bound."""
    return _with_margin(input_bound * price.input_rate + max_output_tokens * price.output_rate)


def embedding_reservation(price: EmbeddingPrice, input_bound: int) -> int:
    return _with_margin(input_bound * price.rate)


def generation_cost(price: GenerationPrice, input_tokens: int, cached_tokens: int, output_tokens: int) -> int:
    return ((input_tokens - cached_tokens) * price.input_rate + cached_tokens * price.cached_input_rate
            + output_tokens * price.output_rate)
