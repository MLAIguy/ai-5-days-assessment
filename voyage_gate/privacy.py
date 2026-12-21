"""Active PII redaction scrubber for LLM prompts, Memory Bank storage, logs, and traces.

Instead of failing legitimate user requests that include contact details or payment
numbers, VoyageGate actively scrubs sensitive tokens in-place (`[REDACTED_EMAIL]`,
`[REDACTED_PHONE]`, `[REDACTED_CARD]`, `[REDACTED_SSN]`, `[REDACTED_PASSPORT]`)
before data reaches Gemini, long-term memory, or observability sinks.
"""

from __future__ import annotations

import copy
import re
from typing import Any

_CREDIT_CARD_RE = re.compile(r"\b(?:\d[ -]*?){15,16}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Matches US/international phone numbers such as 415-555-0199, (415) 555-0199, +1 415 555 0199
# while avoiding YYYY-MM-DD ISO dates.
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\b\d{3})[\s.-]\d{3}[\s.-]\d{4}\b"
)
_PASSPORT_RE = re.compile(r"(?i)\bpassport(?:\s*(?:no|number|#|:))?\s+[A-Z0-9]{6,9}\b")


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Redact PII tokens in `text` and return `(sanitized_text, matched_categories)`."""
    if not text:
        return text, []

    categories: list[str] = []
    sanitized = text

    for label, pattern, replacement in (
        ("ssn", _SSN_RE, "[REDACTED_SSN]"),
        ("credit_card", _CREDIT_CARD_RE, "[REDACTED_CARD]"),
        ("email", _EMAIL_RE, "[REDACTED_EMAIL]"),
        ("phone", _PHONE_RE, "[REDACTED_PHONE]"),
        ("passport", _PASSPORT_RE, "passport [REDACTED_PASSPORT]"),
    ):
        if pattern.search(sanitized):
            categories.append(label)
            sanitized = pattern.sub(replacement, sanitized)

    return sanitized, categories


def sanitize_value(value: Any) -> Any:
    """Recursively redact PII across strings, dicts, lists, and tuples."""
    if isinstance(value, str):
        cleaned, _ = redact_pii(value)
        return cleaned
    if isinstance(value, dict):
        return {str(k): sanitize_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(sanitize_value(item) for item in value)
    return value


def sanitize_session_copy(session: Any) -> Any:
    """Return a deep copy of an ADK `Session` with PII scrubbed from all events and state."""
    cloned = copy.deepcopy(session)
    if hasattr(cloned, "state") and isinstance(cloned.state, dict):
        for k, v in list(cloned.state.items()):
            cloned.state[k] = sanitize_value(v)

    events = getattr(cloned, "events", None) or []
    for ev in events:
        content = getattr(ev, "content", None) or ev
        parts = getattr(content, "parts", None) or []
        for part in parts:
            if getattr(part, "text", None):
                part.text, _ = redact_pii(part.text)
    return cloned
