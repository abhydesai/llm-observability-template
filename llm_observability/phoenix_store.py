"""The only file that knows Phoenix: the exporter, the project and the span kinds."""

import httpx
import requests
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from requests.auth import AuthBase

from llm_observability import span_attribute_names as names
from llm_observability.feedback import Feedback, RequestRef
from llm_observability.observability_settings import ObservabilitySettings
from llm_observability.store import Store

# Phoenix's own names, from OpenInference; docs/spec/phoenix.md says what each does.
PROJECT_NAME = "openinference.project.name"
SPAN_KIND = "openinference.span.kind"

# Model calls and tool calls need no kind: Phoenix reads their GenAI names.
SPAN_KINDS = {
    names.REQUEST_STEP: {SPAN_KIND: "CHAIN"},
    names.RETRIEVAL_STEP: {SPAN_KIND: "RETRIEVER"},
    names.WAIT_STEP: {SPAN_KIND: "CHAIN"},
}


class StoreKeyOnly(AuthBase):
    """Sets the authorization header of each export from the settings alone.

    It runs after the exporter has merged OpenTelemetry's header variables, so an
    authorization header set there for another collector never reaches Phoenix.
    """

    def __init__(self, store_api_key: str | None) -> None:
        self._store_api_key = store_api_key

    def __call__(self, r: requests.PreparedRequest) -> requests.PreparedRequest:
        r.headers.pop("Authorization", None)  # `r` is requests' own name for it
        if self._store_api_key:
            r.headers["Authorization"] = f"Bearer {self._store_api_key}"
        return r


class PhoenixFeedbackStore:
    """Writes feedback as an annotation on the request's span. Built in step 3.2."""

    def __init__(
        self, settings: ObservabilitySettings, transport: httpx.BaseTransport | None
    ) -> None:
        self._settings = settings
        self._transport = transport

    def write_feedback(self, request: RequestRef, feedback: Feedback) -> None:
        raise NotImplementedError("feedback is not built yet")


def phoenix_store(
    settings: ObservabilitySettings, *, transport: httpx.BaseTransport | None = None
) -> Store:
    """The store for a Phoenix at `settings.store_url`, with its key as a bearer key.

    `transport` is for the feedback call; a test passes a mock one. `store_url` is
    Phoenix's base address with its scheme, as in `http://localhost:6006`; only a
    trailing slash is removed, and the address is not checked further.
    OpenTelemetry's own `OTEL_EXPORTER_OTLP_*` variables still apply to the exporter,
    except that the authorization header comes from the settings alone.
    """
    session = requests.Session()
    session.auth = StoreKeyOnly(settings.store_api_key)
    exporter = OTLPSpanExporter(
        endpoint=f"{settings.store_url.rstrip('/')}/v1/traces", session=session
    )
    return Store(
        span_exporter=exporter,
        resource_attributes={PROJECT_NAME: settings.project_name},
        step_attributes=SPAN_KINDS,
        feedback_store=PhoenixFeedbackStore(settings, transport),
    )
