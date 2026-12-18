"""Reads and writes the `traceparent` header, so one trace crosses to another service.

Only `traceparent` and `tracestate` are read and written. Baggage is not, because it can
carry customer data to another service.
"""

from collections.abc import Mapping

from opentelemetry.context import Context
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

TRACE_HEADERS = ("traceparent", "tracestate")
_propagator = TraceContextTextMapPropagator()


def read_incoming_context(headers: Mapping[str, str] | None) -> Context:
    """Returns the context an incoming `traceparent` names, or an empty one.

    Header names are matched in any letter case. A missing or malformed header gives an
    empty context, so the request starts a new trace; nothing raises. A value that is
    not a string, such as bytes from a web framework, is passed over. Where two names
    differ only in case, the last one wins; this is not meant to cover every input.
    """
    carrier = {
        key.lower(): value
        for key, value in (headers or {}).items()
        if isinstance(key, str)
        and isinstance(value, str)
        and key.lower() in TRACE_HEADERS
    }
    return _propagator.extract(carrier, context=Context())


def current_trace_headers(context: Context | None = None) -> dict[str, str]:
    """Returns the headers that name the span of `context`, or else the current span.

    Outside any span they are empty.
    """
    headers: dict[str, str] = {}
    _propagator.inject(headers, context=context)
    return headers
