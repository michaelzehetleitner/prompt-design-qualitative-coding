"""Sanitized provider failures: class, HTTP status, code and the head of the provider's own message; no header,
no exception text of ours, nothing key-like."""

from __future__ import annotations

import re

from study_common.cutter_io import canonical_json


class ProviderError(RuntimeError):
    """A deliberately sanitized failure, without provider exception contents."""

    def __init__(self, message, diagnostic=None):
        self.diagnostic = diagnostic
        suffix = "" if diagnostic is None else " " + canonical_json(diagnostic)
        super().__init__(message + suffix)


class BudgetExceeded(ProviderError):
    pass


class RequestAlreadyAttempted(ProviderError):
    """The ledger holds this exact request without a success; ``diagnostic`` names its recorded status
    (``recorded_status``) and failure (``recorded_failure``), so a caller can tell a refusal from an unknown outcome."""


ALLOWED_CODES = {"model_not_found", "invalid_api_key", "insufficient_quota", "unsupported_parameter",
                 "unsupported_value", "invalid_value", "invalid_request_error", "rate_limit_exceeded",
                 "context_length_exceeded", "permission_denied", "organization_restricted",
                 "invalid_json_schema", "access_terminated", "billing_hard_limit_reached"}
ALLOWED_PARAMETERS = {"model", "reasoning", "reasoning.effort", "service_tier", "max_output_tokens",
                      "input", "store", "tools", "temperature", "dimensions", "encoding_format", "messages",
                      "max_completion_tokens", "reasoning_effort"}
MESSAGE_HEAD_CHARACTERS = 300  # the head of the provider's message kept in a diagnostic
_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")  # a provider error code is an identifier
# Key-like spans, replaced before the head is cut: API keys (also masked ones, "sk-proj-****abcd"), bearer tokens,
# "key=..." pairs, and any long run of letters, digits, "_" and "-" (keys, tokens, organisation and request ids).
_KEY_LIKE = (
    (re.compile(r"\bsk-[A-Za-z0-9_\-*.]+"), "sk-[redacted]"),
    (re.compile(r"(?i)\bbearer\s+\S+"), "Bearer [redacted]"),
    (re.compile(r"(?i)\b(api[_ -]?key|token|secret|password|authorization)(\s*[:=]\s*)\S+"), r"\1\2[redacted]"),
    (re.compile(r"[A-Za-z0-9_\-]{32,}"), "[redacted]"),
)

# --- what a failure is (a caller's retry rule needs the kind) -----------------------------------------------------
TRANSPORT_CLASSES = {"APIConnectionError", "APITimeoutError", "ConnectionError", "TimeoutError", "Timeout"}
TRANSPORT_STATUS = {408, 409, 429}  # request timeout, conflict, rate limit: the provider asks to come back later
# Rejections that hit every request alike (the key, the account, the model, a request setting): they stop a stage
# instead of being taken for one request's content.
CONFIGURATION_STATUS = {401, 403, 404}
CONFIGURATION_CODES = {"model_not_found", "invalid_api_key", "insufficient_quota", "unsupported_parameter",
                       "unsupported_value", "permission_denied", "organization_restricted", "access_terminated",
                       "billing_hard_limit_reached", "invalid_json_schema"}
CONFIGURATION_PARAMETERS = {"model", "reasoning", "reasoning.effort", "service_tier", "max_output_tokens", "store",
                            "tools", "temperature", "dimensions", "encoding_format", "max_completion_tokens",
                            "reasoning_effort"}


def message_head(text, limit=MESSAGE_HEAD_CHARACTERS):
    """The first ``limit`` characters of a provider message, whitespace collapsed, key-like spans replaced."""
    if not isinstance(text, str):
        return None
    text = " ".join(text.split())
    for pattern, replacement in _KEY_LIKE:
        text = pattern.sub(replacement, text)
    return text[:limit] or None


def provider_message(error):
    """The provider's own message from the error's parsed response body (never the exception text or a header)."""
    body = getattr(error, "body", None)
    for _ in range(2):  # OpenAI's SDK keeps the inner {"message", "type", ...}; Anthropic's {"error": {...}}
        if not isinstance(body, dict):
            return None
        if isinstance(body.get("message"), str):
            return body["message"]
        body = body.get("error")
    return None


def sanitize_provider_failure(error):
    """Fixed fields only: class name, HTTP status, an identifier-shaped code, an allowlisted parameter, and the
    head of the provider's message (:func:`message_head`). Never the exception text, a header or a request."""

    def class_name(value):
        name = type(value).__name__
        return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name) else "UnknownError"

    result = {"error_class": class_name(error)}
    status = getattr(error, "status_code", None)
    if type(status) is int and 100 <= status <= 599:
        result["status_code"] = status
    code, parameter = getattr(error, "code", None), getattr(error, "param", None)
    if isinstance(code, str) and (code in ALLOWED_CODES or _CODE.fullmatch(code)):
        result["code"] = code
    if isinstance(parameter, str) and parameter in ALLOWED_PARAMETERS:
        result["parameter"] = parameter
    message = message_head(provider_message(error))
    if message:
        result["message"] = message
    cause = error.__cause__
    if cause is not None:
        result["cause_class"] = class_name(cause)
    return result


def provider_refused(diagnostic):
    """Whether the provider answered with an HTTP 4xx: it refused the request before running it, and charges
    nothing for it."""
    status = (diagnostic or {}).get("status_code")
    return type(status) is int and 400 <= status <= 499


def failure_kind(diagnostic):
    """``"transport"`` (connection, timeout, server error, rate limit: retried, not counted), ``"rejected"`` (the
    provider refused this request's content: a content failure), ``"configuration"`` (a refusal that would hit
    every request) or ``"other"`` (usage unavailable, our own checks)."""
    diagnostic = diagnostic or {}
    status, code = diagnostic.get("status_code"), diagnostic.get("code")
    if code in CONFIGURATION_CODES or status in CONFIGURATION_STATUS \
            or diagnostic.get("parameter") in CONFIGURATION_PARAMETERS:
        return "configuration"
    if diagnostic.get("error_class") in TRANSPORT_CLASSES or status in TRANSPORT_STATUS \
            or (type(status) is int and status >= 500):
        return "transport"
    if provider_refused(diagnostic):
        return "rejected"
    return "other"
