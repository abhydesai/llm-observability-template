"""The only file that knows Phoenix: the exporter, the project, the span kinds and the
feedback call.
"""

import time
from collections.abc import Callable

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


# Phoenix answers 404 for a span it has not stored yet, and takes it seconds later.
FEEDBACK_TRIES = 5
PAUSE_BETWEEN_TRIES_SECONDS = 1.0
FEEDBACK_TIMEOUT_SECONDS = 5.0


class SpanNotStoredYet(Exception):
    """Phoenix still did not have the request's span after the last try."""


class PhoenixFeedbackStore:
    """Writes feedback as one annotation on the request's span."""

    def __init__(
        self,
        settings: ObservabilitySettings,
        transport: httpx.BaseTransport | None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._url = f"{settings.store_url.rstrip('/')}/v1/span_annotations"
        self._headers = {}
        if settings.store_api_key:
            self._headers["Authorization"] = f"Bearer {settings.store_api_key}"
        # One client for the store's life, closed with the process: closing a client
        # also closes its transport.
        self._client = httpx.Client(transport=transport, timeout=FEEDBACK_TIMEOUT_SECONDS)
        self._sleep = sleep

    def write_feedback(self, request: RequestRef, feedback: Feedback) -> None:
        """Sends the annotation, trying again while Phoenix answers 404. Raises on any
        other error status, a timeout or a connection error, which are not tried again,
        and after the last 404. With Phoenix slow to answer, the caller can wait about
        half a minute in all.
        """
        body = {"data": [annotation(request, feedback)]}
        for attempt in range(FEEDBACK_TRIES):
            if attempt:
                self._sleep(PAUSE_BETWEEN_TRIES_SECONDS)
            response = self._client.post(
                self._url, params={"sync": "true"}, json=body, headers=self._headers
            )
            if response.status_code != httpx.codes.NOT_FOUND:
                response.raise_for_status()
                return
        raise SpanNotStoredYet(f"no span after {FEEDBACK_TRIES} tries")


def annotation(request: RequestRef, feedback: Feedback) -> dict[str, object]:
    """A person's feedback as a Phoenix annotation, with no score. Fields not set are
    left out, and so is `result` when it would be empty.
    """
    given = {"label": feedback.rating, "explanation": feedback.note}
    result = {key: value for key, value in given.items() if value is not None}
    item: dict[str, object] = {
        "span_id": request.span_id,
        "name": "human_feedback",
        "annotator_kind": "HUMAN",
    }
    if result:
        item["result"] = result
    if feedback.correction is not None:
        item["metadata"] = {"correction": feedback.correction}
    return item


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
