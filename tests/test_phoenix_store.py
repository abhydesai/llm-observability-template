"""Rule 20 for spans and the library part of rule 16: the Phoenix store's span side."""

from collections.abc import Iterator, Sequence

import pytest
import requests
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)
from opentelemetry.proto.common.v1.common_pb2 import KeyValue
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from requests.adapters import HTTPAdapter

from llm_observability.create_observability import create_observability
from llm_observability.observability_settings import ObservabilitySettings
from llm_observability.observe_steps import Observability
from llm_observability.store import Store
from tests.recording_store import FeedbackList, keep_text

STORE_KEY = "store-key-made-up-1234"


class PhoenixStandIn:
    """Answers every request the span exporter sends with 200, and keeps it."""

    def __init__(self) -> None:
        self.sent: list[requests.PreparedRequest] = []

    def send(
        self, adapter: object, request: requests.PreparedRequest, **_: object
    ) -> requests.Response:
        self.sent.append(request)
        response = requests.Response()
        response.status_code = 200
        response._content = b""
        response.request = request
        return response


@pytest.fixture
def phoenix(monkeypatch: pytest.MonkeyPatch) -> Iterator[PhoenixStandIn]:
    stand_in = PhoenixStandIn()
    monkeypatch.setattr(
        HTTPAdapter,
        "send",
        lambda adapter, request, **kwargs: stand_in.send(adapter, request, **kwargs),
    )
    yield stand_in


def run_every_kind_of_step(observability: Observability) -> str:
    with observability.request("ask"):
        with observability.retrieval("search"), observability.tool_call("lookup"):
            pass
        with observability.model_call(provider="made-up", model="m"):
            pass
        pending = observability.begin_wait("approval")
    observability.finish_wait(pending)
    return "the answer"


def exported(phoenix: PhoenixStandIn) -> list[ExportTraceServiceRequest]:
    """Every export request sent, read back from its body: protobuf, not compressed."""
    bodies = []
    for request in phoenix.sent:
        body = ExportTraceServiceRequest()
        body.ParseFromString(request.body)
        bodies.append(body)
    return bodies


def as_dict(attributes: Sequence[KeyValue]) -> dict[str, str]:
    return {a.key: a.value.string_value for a in attributes}


@pytest.mark.parametrize(
    "store_url", ["http://phoenix.test:6006", "http://phoenix.test:6006/"]
)
def test_spans_go_to_the_store_address_with_the_key_as_a_bearer_key(
    phoenix: PhoenixStandIn, store_url: str
) -> None:
    settings = ObservabilitySettings(
        project_name="shop", store_url=store_url, store_api_key=STORE_KEY
    )
    observability = create_observability(settings, redact=keep_text)
    run_every_kind_of_step(observability)
    observability.shutdown()
    assert phoenix.sent
    for request in phoenix.sent:
        assert request.method == "POST"
        assert request.url == "http://phoenix.test:6006/v1/traces"
        assert request.headers["Authorization"] == f"Bearer {STORE_KEY}"


@pytest.mark.parametrize(
    "variable", ["OTEL_EXPORTER_OTLP_HEADERS", "OTEL_EXPORTER_OTLP_TRACES_HEADERS"]
)
@pytest.mark.parametrize("store_api_key", [None, STORE_KEY])
def test_an_authorization_header_in_opentelemetry_variables_never_reaches_phoenix(
    phoenix: PhoenixStandIn,
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
    store_api_key: str | None,
) -> None:
    monkeypatch.setenv(variable, "Authorization=Bearer%20other-collector-key")
    settings = ObservabilitySettings(project_name="shop", store_api_key=store_api_key)
    observability = create_observability(settings, redact=keep_text)
    run_every_kind_of_step(observability)
    observability.shutdown()
    assert phoenix.sent
    for request in phoenix.sent:
        given = request.headers.get("Authorization")
        assert given == (f"Bearer {STORE_KEY}" if store_api_key else None)


def test_with_no_key_no_authorization_header_is_sent(phoenix: PhoenixStandIn) -> None:
    observability = create_observability(
        ObservabilitySettings(project_name="shop"), redact=keep_text
    )
    run_every_kind_of_step(observability)
    observability.shutdown()
    assert phoenix.sent
    for request in phoenix.sent:
        assert request.url == "http://localhost:6006/v1/traces"
        assert "Authorization" not in request.headers


def test_spans_name_the_project_and_carry_the_span_kinds_phoenix_shows(
    phoenix: PhoenixStandIn,
) -> None:
    observability = create_observability(
        ObservabilitySettings(project_name="shop"), redact=keep_text
    )
    run_every_kind_of_step(observability)
    observability.shutdown()
    kinds = {}
    for body in exported(phoenix):
        for resource_spans in body.resource_spans:
            resource = as_dict(resource_spans.resource.attributes)
            assert resource["openinference.project.name"] == "shop"
            assert resource["service.name"] == "shop"
            for span in (s for scope in resource_spans.scope_spans for s in scope.spans):
                kinds[span.name] = as_dict(span.attributes).get("openinference.span.kind")
    assert kinds == {
        "ask": "CHAIN",
        "search": "RETRIEVER",
        "approval": "CHAIN",
        "chat m": None,
        "execute_tool lookup": None,
    }


class BrokenExporter(SpanExporter):
    """An exporter that raises on every call, as a store that is down may."""

    def __init__(self) -> None:
        self.exports_tried = 0

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        self.exports_tried += 1
        raise ConnectionError("the store is down")

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        raise ConnectionError("the store is down")

    def shutdown(self) -> None:
        raise ConnectionError("the store is down")


def test_an_exporter_that_raises_changes_no_answer_and_raises_nothing() -> None:
    exporter = BrokenExporter()
    store = Store(
        span_exporter=exporter,
        resource_attributes={},
        step_attributes={},
        feedback_store=FeedbackList(),
    )
    observability = create_observability(
        ObservabilitySettings(project_name="shop"), redact=keep_text, store=store
    )

    def answer() -> str:
        result = run_every_kind_of_step(observability)
        observability.flush()  # the export, and its failure, happen inside the call
        assert exporter.exports_tried > 0
        return result

    assert answer() == "the answer"
    observability.shutdown()
