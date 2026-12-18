"""Rules 18 and 19: the project on every span, and the store's attributes per step."""

from opentelemetry import trace

from tests.recording_store import STEP_ATTRIBUTES, Recording, start_recording


def test_every_span_resource_names_the_project(recording: Recording) -> None:
    with recording.observability.request("ask"), recording.observability.retrieval("x"):
        pass
    spans = recording.spans()
    assert len(spans) == 2
    for span in spans:
        assert span.resource.attributes["service.name"] == "the-project"
        assert span.resource.attributes["made_up.project"] == "the-project"


def test_each_kind_of_step_carries_the_attributes_the_store_gives_it(
    recording: Recording,
) -> None:
    observability = recording.observability
    with observability.request("ask"):
        with observability.retrieval("search"):
            pass
        with observability.tool_call("lookup"):
            pass
        with observability.model_call(provider="made-up", model="m"):
            pass
    expected = {
        "ask": "request",
        "search": "retrieval",
        "execute_tool lookup": "tool_call",
        "chat m": "model_call",
    }
    for name, step in expected.items():
        attributes = recording.span(name).attributes
        assert attributes["llm_observability.step"] == step
        assert attributes["made_up.kind"] == STEP_ATTRIBUTES[step]["made_up.kind"]


def test_the_provider_is_not_made_opentelemetry_global(recording: Recording) -> None:
    assert trace.get_tracer_provider() is not recording.observability.tracer_provider


def test_a_store_cannot_replace_the_project_on_the_resource() -> None:
    recording = start_recording(resource_attributes={"service.name": "made-up"})
    with recording.observability.request("ask"):
        pass
    assert recording.span("ask").resource.attributes["service.name"] == "the-project"
    recording.observability.shutdown()
