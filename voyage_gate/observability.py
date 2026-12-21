"""OpenTelemetry tracing setup, PII-redacted structured logging, and span ring buffer."""

from __future__ import annotations

import contextvars
import json
import logging
import sys
from collections import deque
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)

from voyage_gate.config import get_settings
from voyage_gate.privacy import sanitize_value

current_session_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "voyage_gate_session_id", default="global"
)


class RingBufferSpanExporter(SpanExporter):
    """Captures recent PII-sanitized OpenTelemetry spans in memory for diagnostics."""

    def __init__(self, maxlen: int = 400) -> None:
        self._spans: deque[dict[str, Any]] = deque(maxlen=maxlen)

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        for span in spans:
            start_ns = span.start_time or 0
            end_ns = span.end_time or start_ns
            duration_ms = round(max(0.0, (end_ns - start_ns) / 1_000_000.0), 2)
            raw_attrs = dict(span.attributes or {})
            clean_attrs = sanitize_value(raw_attrs)
            session_id = str(clean_attrs.get("voyage_gate.session_id") or current_session_id.get())
            self._spans.append(
                {
                    "trace_id": f"{span.context.trace_id:032x}" if span.context else "",
                    "span_id": f"{span.context.span_id:016x}" if span.context else "",
                    "parent_span_id": f"{span.parent.span_id:016x}" if span.parent else None,
                    "name": span.name,
                    "session_id": session_id,
                    "duration_ms": duration_ms,
                    "status": span.status.status_code.name if span.status else "UNSET",
                    "timestamp": datetime.fromtimestamp(start_ns / 1e9, tz=UTC).isoformat()
                    if start_ns
                    else datetime.now(tz=UTC).isoformat(),
                    "attributes": clean_attrs,
                }
            )
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None

    def get_spans(self, session_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        items = list(self._spans)
        if session_id:
            items = [s for s in items if s.get("session_id") == session_id]
        return items[-limit:]

    def clear(self) -> None:
        self._spans.clear()


_RING_EXPORTER = RingBufferSpanExporter()
_INITIALIZED = False


def init_observability() -> TracerProvider:
    """Initialize OpenTelemetry TracerProvider and structured JSON logging idempotently."""
    global _INITIALIZED
    settings = get_settings()

    root_logger = logging.getLogger("voyage_gate")
    if not root_logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))

    current_provider = trace.get_tracer_provider()
    if _INITIALIZED and isinstance(current_provider, TracerProvider):
        return current_provider

    if isinstance(current_provider, TracerProvider):
        current_provider.add_span_processor(SimpleSpanProcessor(_RING_EXPORTER))
        _INITIALIZED = True
        return current_provider

    resource = Resource.create(
        {
            "service.name": settings.otel_service_name,
            "service.version": "0.2.0",
        }
    )
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(SimpleSpanProcessor(_RING_EXPORTER))

    if settings.otel_exporter_endpoint:
        otlp_exporter = OTLPSpanExporter(endpoint=settings.otel_exporter_endpoint)
        provider.add_span_processor(BatchSpanProcessor(otlp_exporter))

    trace.set_tracer_provider(provider)
    _INITIALIZED = True
    return provider


def get_tracer(component: str = "voyage_gate") -> trace.Tracer:
    """Return an OpenTelemetry tracer, ensuring provider setup."""
    init_observability()
    return trace.get_tracer(component)


def get_span_exporter() -> RingBufferSpanExporter:
    """Access the in-memory ring-buffer span exporter."""
    init_observability()
    return _RING_EXPORTER


def log_structured(event: str, **fields: Any) -> None:
    """Emit a single-line PII-redacted structured JSON log record."""
    logger = logging.getLogger("voyage_gate")
    sanitized_fields = sanitize_value(fields)
    payload = {
        "timestamp": datetime.now(tz=UTC).isoformat(),
        "event": event,
        "session_id": current_session_id.get(),
        **sanitized_fields,
    }
    logger.info(json.dumps(payload, default=str))
