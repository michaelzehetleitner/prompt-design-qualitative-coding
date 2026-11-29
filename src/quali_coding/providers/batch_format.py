"""The study's requests as the shared Batch code (study_common.llm_batch) sends them: Chat Completions, with the
answer schema of each request as the provider-enforced answer format (strict mode).

The shared code builds every request body and writes the upload files itself. This module only turns a study
request (id, messages, schema) into the shared code's input and measures the line the shared code writes for it,
so that pilot selection and file-size planning measure exactly what is sent.
"""
import hashlib
import json

from study_common.llm_batch.batch import CUSTOM_ID_CHARACTERS, MeteredBatch
from study_common.llm_batch.client import CHAT_ENDPOINT, MeteredClient

# The endpoint the requests go to. The preregistration (Q8) reads it.
BATCH_ENDPOINT = CHAT_ENDPOINT
SCHEMA_NAME = "coding_judgments"


def batch_item(request: dict) -> dict:
    """The shared code's input for one study request: its messages and its schema as the answer format."""
    return {"messages": request["messages"],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": SCHEMA_NAME, "schema": request["schema"], "strict": True}}}


def messages_digest(messages: list) -> str:
    # Insertion order is part of the experiment, so it is part of the digest.
    encoded = json.dumps(messages, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class KnownMessages:
    """The message check the shared code demands: only the exact messages of a known study request go out."""

    def __init__(self, requests=()):
        self.digests = {messages_digest(request["messages"]) for request in requests}

    def add(self, request: dict) -> None:
        self.digests.add(messages_digest(request["messages"]))

    def __call__(self, messages: list) -> None:
        if messages_digest(messages) not in self.digests:
            raise ValueError("A message list does not belong to any request of the study's prompt files")


def study_client(ledger, model: str, reasoning_effort: str, answer_token_cap: int, *,
                 credential_file=None, timeout_seconds: int | None = None) -> MeteredClient:
    """The shared client for Chat Completions; its output limit is the study's cap, not the shared default.
    The key: OPENAI_API_KEY in the environment, else ``credential_file`` (read by path, never executed).
    ``timeout_seconds``: how long a synchronous call waits (None: the shared default)."""
    options = {} if timeout_seconds is None else {"timeout_seconds": timeout_seconds}
    return MeteredClient(ledger, credential_file=credential_file, model_id=model, reasoning=reasoning_effort,
                         endpoint=CHAT_ENDPOINT, max_output_tokens_limit=answer_token_cap, **options)


class BatchLines:
    """Measures, offline, the upload-file line the shared code writes for a study request."""

    def __init__(self, model: str, reasoning_effort: str, answer_token_cap: int):
        # No ledger and no key: request_plan only builds the body and its key locally.
        client = study_client(None, model, reasoning_effort, answer_token_cap)
        self.batch = MeteredBatch(client, stage="measure", validate_messages=lambda messages: None,
                                  max_output_tokens=answer_token_cap, work_directory="unused")

    def line(self, request: dict) -> bytes:
        body, key, _ = self.batch.request_plan(batch_item(request))
        # The envelope as MeteredBatch._add_planned writes it.
        line = json.dumps({"custom_id": key[:CUSTOM_ID_CHARACTERS], "method": "POST", "url": self.batch.endpoint,
                           "body": body}, ensure_ascii=False, separators=(",", ":"))
        return (line + "\n").encode("utf-8")

    def reservation_nanodollars(self, request: dict) -> int:
        """The shared code's upper bound on the cost of one attempt, at batch prices."""
        return self.batch.request_plan(batch_item(request))[2]
