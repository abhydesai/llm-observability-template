"""The helpers that record a request's steps as spans: the `Observability` object."""

import json
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from typing import TypedDict

from opentelemetry.context import Context
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Span, Status, StatusCode

from llm_observability import span_attribute_names as names
from llm_observability.capture_content import ContentCapture, Redactor
from llm_observability.feedback import Feedback, RequestRef, record_feedback
from llm_observability.observability_settings import ObservabilitySettings
from llm_observability.store import Store
from llm_observability.trace_headers import current_trace_headers, read_incoming_context
from llm_observability.wait_on_person import PendingWait, begin_wait, finish_wait

AttributeValue = str | bool | int | float


class ChatMessage(TypedDict):
    """One message of a prompt, in the chat format."""

    role: str
    content: str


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
    """A model call's handle: the prompt, the reply and the token counts go through it."""

    def __init__(self, span: Span, capture: ContentCapture) -> None:
        super().__init__(span)
        self._capture = capture

    def record_prompt(self, messages: Sequence[ChatMessage]) -> None:
        """Records the prompt through the capture path."""
        texts = self._capture.redacted(
            self._span, [message["content"] for message in messages], "prompt"
        )
        if texts is not None:
            roles = [message["role"] for message in messages]
            self._span.set_attribute(names.INPUT_MESSAGES, _messages_json(roles, texts))

    def record_reply(
        self,
        text: str,
        *,
        model: str | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        """Records the model's name and the token counts as given, and the reply's text
        through the capture path. A count that is None is left out, not written as zero.
        """
        given = {
            names.RESPONSE_MODEL: model,
            names.INPUT_TOKENS: input_tokens,
            names.OUTPUT_TOKENS: output_tokens,
        }
        for name, value in given.items():
            if value is not None:
                self._span.set_attribute(name, value)
        texts = self._capture.redacted(self._span, [text], "reply")
        if texts is not None:
            reply = _messages_json([names.REPLY_ROLE], texts)
            self._span.set_attribute(names.OUTPUT_MESSAGES, reply)


def _messages_json(roles: Sequence[str], texts: Sequence[str]) -> str:
    """Messages in the form of OpenTelemetry's GenAI conventions, as one JSON string."""
    messages = [
        {"role": role, "parts": [{"type": "text", "content": text}]}
        for role, text in zip(roles, texts, strict=True)
    ]
    return json.dumps(messages, ensure_ascii=False)


def mark_failed(span: Span, error: Exception, capture: ContentCapture) -> None:
    """Marks a span failed: status ERROR with no description, and the exception's class.

    The exception's message is text that may hold personal data, so it goes on an
    `exception` event only through the capture path.
    """
    span.set_status(Status(StatusCode.ERROR))
    span.set_attribute(names.ERROR_TYPE, type(error).__name__)
    if not capture.records_text(span):
        return  # the message is not read at all, so a broken `__str__` cannot fail here
    try:
        message = str(error)
    except Exception as failure:  # noqa: BLE001  # the caller's exception goes on
        capture.drop(
            span, "exception message", f"reading it raised {type(failure).__name__}"
        )
        return
    texts = capture.redacted(span, [message], "exception message")
    if texts is not None:
        span.add_event(names.EXCEPTION_EVENT, {names.EXCEPTION_MESSAGE: texts[0]})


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
        self._capture = ContentCapture(settings.capture_content, redact)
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
            names.MODEL_CALL_STEP,
            f"chat {model}",
            attributes,
            lambda span: ModelCallHandle(span, self._capture),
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

    def record_feedback(self, request: RequestRef | None, feedback: Feedback) -> bool:
        """Records what a person said about one answer; true only if the store took it.

        The correction and the note are redacted whatever the capture setting is. When
        there is feedback to send, the finished spans are sent first, so the store has
        the request's span before the feedback names it. A flush that raises counts
        as a store error.
        """
        return record_feedback(
            request, feedback, write=self._send_spans_then_feedback, redact=self._redact
        )

    def _send_spans_then_feedback(self, request: RequestRef, feedback: Feedback) -> None:
        self.flush()
        self._store.feedback_store.write_feedback(request, feedback)

    def outgoing_headers(self) -> dict[str, str]:
        """Returns the headers to send to another service, naming the current span."""
        return current_trace_headers()

    def flush(self) -> None:
        """Sends the finished spans to the store now. While the store cannot be reached,
        this waits for the exporter's retries, about ten seconds.
        """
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
        make_handle: Callable[[Span], H],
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
                yield make_handle(span)
            except Exception as error:
                mark_failed(span, error, self._capture)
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
