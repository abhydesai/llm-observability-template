"""Builds the tracer provider and the `Observability` object an application keeps."""

import time
from collections.abc import Callable

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_ON

from llm_observability import span_attribute_names as names
from llm_observability.capture_content import Redactor
from llm_observability.observability_settings import ObservabilitySettings
from llm_observability.observe_steps import Observability
from llm_observability.store import Store


def create_observability(
    settings: ObservabilitySettings,
    *,
    redact: Redactor,
    store: Store,
    clock_unix_nano: Callable[[], int] = time.time_ns,
) -> Observability:
    """Creates the object whose helpers record each step and send it to the store.

    `redact` has no default, so text sent to the store unredacted is a line the team
    wrote. Every text recorded passes through it first.

    Every trace is kept, whatever an incoming header says, and the provider is not set
    as OpenTelemetry's global one, so it does not change what other code records.
    """
    resource = Resource.create(
        {**store.resource_attributes, names.SERVICE_NAME: settings.project_name}
    )
    provider = TracerProvider(resource=resource, sampler=ALWAYS_ON)
    provider.add_span_processor(BatchSpanProcessor(store.span_exporter))
    return Observability(settings, store, provider, redact, clock_unix_nano)
