"""The helpers that record a request's steps as spans: the `Observability` object."""

from collections.abc import Callable, Generator, Mapping
from contextlib import AbstractContextManager, contextmanager

from opentelemetry.context import Context
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Span, Status, StatusCode

from llm_observability import span_attribute_names as names
from llm_observability.feedback import RequestRef
from llm_observability.observability_settings import ObservabilitySettings
from llm_observability.store import Store
from llm_observability.trace_headers import current_trace_headers, read_incoming_context
from llm_observability.wait_on_person import PendingWait, begin_wait, finish_wait

AttributeValue = str | bool | int | float
Redactor = Callable[[str], str]


class StepHandle:
    """What a helper gives the code inside a step."""

    def __init__(self, span: Span) -> None:
        self._span = span
        context = span.get_span_context()
        # A span that records nothing, as when OTEL_SDK_DISABLED is set, names no trace.
        recorded = context.is_valid and span.is_recording()
        self.trace_id: str | None = format(context.trace_id, "032x") if recorded else None


class RequestHandle(StepHandle):
    """A request's handle, with the reference that feedback on its answer names."""

    def __init__(self, span: Span) -> None:
        super().__init__(span)
        self.request_ref: RequestRef | None = None
        if self.trace_id is not None:
            span_id = format(span.get_span_context().span_id, "016x")
            self.request_ref = RequestRef(trace_id=self.trace_id, span_id=span_id)


class ModelCallHandle(StepHandle):
    """A model call's handle."""


def mark_failed(span: Span, error: Exception) -> None:
    """Marks a span failed: status ERROR with no description, and the exception's class.

    The exception's message is text that may hold personal data, so it is not written.
    """
    span.set_status(Status(StatusCode.ERROR))
    span.set_attribute(names.ERROR_TYPE, type(error).__name__)


class Observability:
    """Opens a span for each step of a request, on the library's own tracer provider."""

    def __init__(
        self,
        settings: ObservabilitySettings,
        store: Store,
        tracer_provider: TracerProvider,
        redact: Redactor,
        clock_unix_nano: Callable[[], int],
    ) -> None:
        self.settings = settings
        self.tracer_provider = tracer_provider
        self._store = store
        self._redact = redact
        self._clock_unix_nano = clock_unix_nano
        self._tracer = tracer_provider.get_tracer("llm_observability")

    def request(
        self,
        name: str,
        *,
        incoming_headers: Mapping[str, str] | None = None,
        attributes: Mapping[str, AttributeValue] | None = None,
    ) -> AbstractContextManager[RequestHandle]:
        """Records a request, with the caller's attributes.

        A valid `traceparent` in `incoming_headers` continues that trace under that
        parent. Without one the request starts a new trace, also when it is opened
        inside a span of other code. Pass only headers from the team's own services,
        since a caller can otherwise choose the trace it joins.
        """
        return self._step(
            names.REQUEST_STEP,
            name,
            {},
            RequestHandle,
            caller_attributes=attributes,
            parent=read_incoming_context(incoming_headers),
        )

    def model_call(
        self, *, provider: str, model: str
    ) -> AbstractContextManager[ModelCallHandle]:
        """Records a call to a model."""
        attributes = {
            names.OPERATION_NAME: names.CHAT_OPERATION,
            names.PROVIDER_NAME: provider,
            names.REQUEST_MODEL: model,
        }
        return self._step(
            names.MODEL_CALL_STEP, f"chat {model}", attributes, ModelCallHandle
        )

    def retrieval(self, name: str) -> AbstractContextManager[StepHandle]:
        """Records a search of documents."""
        return self._step(names.RETRIEVAL_STEP, name, {}, StepHandle)

    def tool_call(self, tool_name: str) -> AbstractContextManager[StepHandle]:
        """Records a call to a tool."""
        attributes = {
            names.OPERATION_NAME: names.EXECUTE_TOOL_OPERATION,
            names.TOOL_NAME: tool_name,
        }
        return self._step(
            names.TOOL_CALL_STEP, f"execute_tool {tool_name}", attributes, StepHandle
        )

    def begin_wait(self, name: str) -> PendingWait:
        """Starts a wait on a person; the application keeps what it returns."""
        return begin_wait(name, self._clock_unix_nano)

    def finish_wait(self, pending: PendingWait) -> dict[str, str]:
        """Records the wait now that the person answered; returns headers naming it.

        The application opens what follows with `request(..., incoming_headers=those)`.
        """
        attributes = self._attributes_for(names.WAIT_STEP, {})
        return finish_wait(pending, self._tracer, attributes, self._clock_unix_nano)

    def outgoing_headers(self) -> dict[str, str]:
        """Returns the headers to send to another service, naming the current span."""
        return current_trace_headers()

    def flush(self) -> None:
        """Sends the finished spans to the store now."""
        self.tracer_provider.force_flush()

    def shutdown(self) -> None:
        """Sends the finished spans and stops recording."""
        self.tracer_provider.shutdown()

    @contextmanager
    def _step[H: StepHandle](
        self,
        step: str,
        span_name: str,
        library_attributes: dict[str, AttributeValue],
        handle_type: type[H],
        caller_attributes: Mapping[str, AttributeValue] | None = None,
        parent: Context | None = None,
    ) -> Generator[H]:
        """Opens a span under `parent`, or else the current span; an exception marks it
        failed and goes on.

        OpenTelemetry's own exception recording is off, because it writes the message.
        A cancellation or an interrupt (not an `Exception`) leaves without failing the
        step.
        """
        with self._tracer.start_as_current_span(
            span_name,
            context=parent,
            attributes=self._attributes_for(step, library_attributes, caller_attributes),
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                yield handle_type(span)
            except Exception as error:
                mark_failed(span, error)
                raise

    def _attributes_for(
        self,
        step: str,
        library_attributes: Mapping[str, AttributeValue],
        caller_attributes: Mapping[str, AttributeValue] | None = None,
    ) -> dict[str, AttributeValue]:
        """A step's attributes: the library's win over the store's, the store's over
        the caller's.
        """
        return {
            **(caller_attributes or {}),
            **self._store.step_attributes.get(step, {}),
            **library_attributes,
            names.STEP: step,
        }
