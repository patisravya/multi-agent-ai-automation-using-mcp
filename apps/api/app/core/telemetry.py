"""OpenTelemetry tracing setup and structured secret-redacting logger."""

from __future__ import annotations

import json
import logging
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from app.core.config import Settings, get_settings
from app.core.security import redact_secrets

_TELEMETRY_INITIALIZED = False


def setup_opentelemetry(settings: Settings | None = None) -> trace.Tracer:
    """Configure OpenTelemetry TracerProvider with optional OTLP exporter."""
    global _TELEMETRY_INITIALIZED
    cfg = settings or get_settings()

    if not _TELEMETRY_INITIALIZED:
        resource = Resource.create(
            {"service.name": cfg.OTEL_SERVICE_NAME, "deployment.environment": cfg.APP_ENV}
        )
        provider = TracerProvider(resource=resource)

        if cfg.OTEL_EXPORTER_OTLP_ENDPOINT:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            exporter = OTLPSpanExporter(endpoint=cfg.OTEL_EXPORTER_OTLP_ENDPOINT)
            provider.add_span_processor(BatchSpanProcessor(exporter))

        trace.set_tracer_provider(provider)
        _TELEMETRY_INITIALIZED = True

    return trace.get_tracer("agentflow.api")


def log_structured(event: str, **fields: Any) -> str:
    """Emit structured JSON log line with secrets/PII automatically redacted."""
    payload = redact_secrets({"event": event, **fields})
    line = json.dumps(payload, default=str)
    logging.getLogger("agentflow").info(line)
    return line
