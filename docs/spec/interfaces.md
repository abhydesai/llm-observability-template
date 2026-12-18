# Interfaces

The settings, the types and the functions. The library is the package
`llm_observability`; the example is the package `support_assistant` beside it. The
library imports nothing from the example.

## Files

| File | What it holds |
|---|---|
| `llm_observability/observability_settings.py` | The settings and their environment variables |
| `llm_observability/create_observability.py` | Builds the tracer provider and the `Observability` object |
| `llm_observability/observe_steps.py` | The helpers for a request, a model call, a retrieval and a tool call |
| `llm_observability/wait_on_person.py` | Saving a wait and recording it when the person answers |
| `llm_observability/trace_headers.py` | Reading and writing the `traceparent` header |
| `llm_observability/capture_content.py` | The only place text reaches a span: the capture setting, then redaction |
| `llm_observability/feedback.py` | The feedback type, `RequestRef` and `record_feedback` |
| `llm_observability/store.py` | The `Store` type, the swap point for the trace store |
| `llm_observability/phoenix_store.py` | The only file that knows Phoenix |
| `llm_observability/span_attribute_names.py` | Every span attribute name |
| `support_assistant/shop_data.py` | The policy notes and the orders |
| `support_assistant/chat_models.py` | The scripted model and the HTTP model |
| `support_assistant/answer_support_question.py` | The assistant's flow |
| `support_assistant/run_demo.py` | The demo command |
| `compose.yaml` | Phoenix on the developer's machine |

## Settings

| Field | Environment variable | Default | What it is |
|---|---|---|---|
| `project_name` | `LLM_OBS_PROJECT` | none, required | The Phoenix project the traces go to |
| `store_url` | `LLM_OBS_STORE_URL` | `http://localhost:6006` | Where the store is |
| `store_api_key` | `LLM_OBS_STORE_API_KEY` | none | Sent as a bearer key with spans and feedback |
| `capture_content` | `LLM_OBS_CAPTURE_CONTENT` | off | Only the exact value `true` turns it on |

Secrets are read from a `.env` file, which git ignores. `.env.example` lists the names.

## Types

```python
AttributeValue = str | bool | int | float
Redactor = Callable[[str], str]


@dataclass(frozen=True)
class ObservabilitySettings:
    project_name: str
    store_url: str = "http://localhost:6006"
    store_api_key: str | None = None
    capture_content: bool = False


class ChatMessage(TypedDict):
    role: str
    content: str


@dataclass(frozen=True)
class PendingWait:  # plain fields, so an application can store it as JSON
    name: str
    traceparent: str | None  # none when nothing was being recorded
    started_at_unix_nano: int


@dataclass(frozen=True)
class RequestRef:  # names one request; plain fields, so it can be stored as JSON
    trace_id: str  # 32 hex characters
    span_id: str  # the request's own span, 16 hex characters


@dataclass(frozen=True)
class Feedback:  # at least one field is set
    rating: str | None = None  # a label the application chooses, such as "good" or "poor"
    correction: str | None = None
    note: str | None = None


class FeedbackStore(Protocol):
    def write_feedback(
        self, request: RequestRef, feedback: Feedback
    ) -> None: ...  # may raise


@dataclass(frozen=True)
class Store:  # SWAP POINT
    span_exporter: SpanExporter
    resource_attributes: Mapping[str, str]
    step_attributes: Mapping[str, Mapping[str, str]]  # extra attributes per kind of step
    feedback_store: FeedbackStore
```

## Library functions

```python
def load_settings_from_environment(environ: Mapping[str, str]) -> ObservabilitySettings

def create_observability(
    settings: ObservabilitySettings,
    *,
    redact: Redactor,                          # SWAP POINT, required
    store: Store | None = None,                # default: phoenix_store(settings)
    clock_unix_nano: Callable[[], int] = time.time_ns,
) -> Observability

class StepHandle:
    trace_id: str | None                       # 32 hex characters; none if not recorded

class RequestHandle(StepHandle):
    request_ref: RequestRef | None             # what feedback names; none if not recorded

class ModelCallHandle(StepHandle):
    def record_prompt(self, messages: Sequence[ChatMessage]) -> None
    def record_reply(self, text: str, *, model: str | None = None,
                     input_tokens: int | None = None,
                     output_tokens: int | None = None) -> None

class Observability:
    tracer_provider: TracerProvider
    def request(self, name: str, *, incoming_headers: Mapping[str, str] | None = None,
                attributes: Mapping[str, AttributeValue] | None = None,
                ) -> AbstractContextManager[RequestHandle]
    def model_call(self, *, provider: str, model: str,
                   ) -> AbstractContextManager[ModelCallHandle]
    def retrieval(self, name: str) -> AbstractContextManager[StepHandle]
    def tool_call(self, tool_name: str) -> AbstractContextManager[StepHandle]
    def begin_wait(self, name: str) -> PendingWait
    def finish_wait(self, pending: PendingWait) -> dict[str, str]
    def outgoing_headers(self) -> dict[str, str]
    def record_feedback(self, request: RequestRef | None, feedback: Feedback) -> bool
    def flush(self) -> None
    def shutdown(self) -> None

# phoenix_store.py
def phoenix_store(settings: ObservabilitySettings, *,
                  transport: httpx.BaseTransport | None = None) -> Store
```

## Behaviour the signatures do not show

**Setup**

- `redact` has no default. Sending text to the store unredacted is then a line the
  team wrote, and not something the library did for them.
- The tracer provider samples every trace, uses a batch processor, and is not set as
  OpenTelemetry's global provider.

**Spans**

- A span is opened with OpenTelemetry's own exception recording turned off. That
  recording writes the exception's message and stack trace whatever the capture
  setting says. The library marks the failure itself: status ERROR with no
  description, and `error.type` with the exception's class name.
- A step is failed exactly when an exception leaves its helper. The same exception
  reaches the caller. A cancellation or an interrupt, such as a stream the client
  closed, is not an `Exception` and does not fail the step.
- Where the caller, the store and the library give an attribute of the same name, the
  library's wins over the store's, and the store's over the caller's. The configured
  project is the resource's `service.name`, whatever the store's resource gives.
- Caller attributes go on the request span only. They are for ids, names and numbers,
  and the README says not to put a user's text in them.

**Trace headers**

- Only `traceparent` and `tracestate` are read and written. Baggage is not, because it
  can carry customer data to another service.
- Header names are matched in any letter case. A missing or malformed header starts a
  new trace and raises nothing.
- A request with no valid incoming header starts a new trace, also when it is opened
  inside a span of other code.
- Incoming headers are trusted. An application passes only headers from its own
  services, since a caller can otherwise choose the trace it joins.

**A wait on a person**

- `begin_wait` saves the current span's header and the time, and adds a "wait started"
  event, with the wait's name as `wait.name`, to the current span, so a wait nobody
  answered can be seen.
- `finish_wait` records the wait as one span that starts at the saved time and ends
  now, or at the saved time if the clock went backwards. Its parent is the span
  `begin_wait` was called under.
- `finish_wait` returns headers that name the wait span. The application opens what
  follows with `request(..., incoming_headers=those)`, so it is the wait's child.

**Text**

- Text reaches a span only through `capture_content.py`: with capture off it is
  dropped; with capture on it goes through `redact`, and the result is recorded.
- If `redact` raises or returns something that is not a string, the text is not
  recorded and the span gets `llm_observability.content_dropped`. The log line names
  the exception's class and holds neither the text nor the exception's message.
- The three kinds of text are a model call's prompt, its reply, and an exception's
  message.
- The prompt and the reply are written as JSON lists of messages in the form of
  OpenTelemetry's GenAI conventions: each message has a `role` and one text part. If
  `redact` fails on one message of a prompt, the whole prompt is left out.

**Tokens**

- Token counts are recorded as the provider gave them. A missing count is absent and
  is not zero.
- The library works out no cost. Phoenix prices a model call from the model's name and
  the token counts.

**Feedback**

- `record_feedback` redacts the correction and the note, whatever the capture setting
  is, since the person sent them to be stored. The rating is a label and is not
  redacted.
- A text that `redact` fails on is left out. If nothing is left, nothing is sent.
- Feedback is recorded against one request, named by its `RequestRef`. The
  application returns the reference with its answer and passes it back with the
  person's feedback. Two requests that a caller sent under one trace each keep their
  own feedback.
- It returns true only when the store took the feedback. A missing reference, a
  malformed id in it, a store error or a timeout gives false and raises nothing.
- In Phoenix a second feedback on the same request replaces the first.

## Span attributes

Names are written in `span_attribute_names.py` and nowhere else, except Phoenix's own
two, `openinference.project.name` and `openinference.span.kind`, which are in
`phoenix_store.py` with the rest of what the library knows of Phoenix.

| Span | Name | Always | Only through the capture path |
|---|---|---|---|
| Request | the caller's name | `llm_observability.step=request`, the caller's attributes | |
| Model call | `chat {model}` | `llm_observability.step=model_call`, `gen_ai.operation.name=chat`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` | `gen_ai.input.messages`, `gen_ai.output.messages` |
| Retrieval | the caller's name | `llm_observability.step=retrieval` | |
| Tool call | `execute_tool {tool}` | `llm_observability.step=tool_call`, `gen_ai.operation.name=execute_tool`, `gen_ai.tool.name` | |
| Wait | the caller's name | `llm_observability.step=wait_on_person` | |
| A failed span | | status ERROR, `error.type` | an `exception` event with `exception.message` |
| A span with dropped text | | `llm_observability.content_dropped=true` | |

The store adds its own attributes per kind of step through `Store.step_attributes`.
Phoenix's are in [phoenix.md](phoenix.md).

## The example

```python
@dataclass(frozen=True)
class ChatReply:
    text: str
    model: str | None
    input_tokens: int | None
    output_tokens: int | None

class ChatModel(Protocol):                                      # SWAP POINT
    provider: str                # with `model`, names the model span before the call
    model: str
    def complete(self, messages: Sequence[ChatMessage]) -> ChatReply: ...

@dataclass(frozen=True)
class PendingRefund:
    order_id: str
    amount: Decimal
    wait: PendingWait
    request: RequestRef | None   # the first request; the answer after the wait is its answer

@dataclass(frozen=True)
class SupportAnswer:
    text: str
    request: RequestRef | None   # passed to `record_feedback` with the customer's rating
    pending_refund: PendingRefund | None

def find_policy(question: str) -> str
def look_up_order(order_id: str, sleep: Callable[[float], None] = time.sleep) -> Order
def answer_support_question(question: str, order_id: str, *,
                            observability: Observability, model: ChatModel,
                            sleep: Callable[[float], None] = time.sleep) -> SupportAnswer
def resume_after_approval(pending: PendingRefund, approved: bool, *,
                          observability: Observability, model: ChatModel) -> SupportAnswer
def mask_email_addresses(text: str) -> str     # the demo's redaction function
def run_demo() -> None                         # uv run python -m support_assistant.run_demo
```

- The policy notes and the orders are a few entries in `shop_data.py`. `find_policy`
  picks the note that shares the most words with the question.
- One order carries a delay in its lookup, which makes the slow request. The delay
  goes through the `sleep` argument, so a test passes its own.
- A question that names "refund" asks for the order's total back. Up to the shop's
  limit the refund is issued; over it, the request ends with `begin_wait` after the
  model's answer, and `resume_after_approval` records the wait and answers the staff
  decision in a second request under the wait span.
- `ScriptedChatModel` returns fixed text and token counts. `HttpChatModel` posts to an
  endpoint in the OpenAI chat format, `POST /v1/chat/completions`, and reads the first
  choice's text, the returned model name, `usage.prompt_tokens` and
  `usage.completion_tokens`.
- The demo uses the HTTP model when `SUPPORT_MODEL_BASE_URL` and `SUPPORT_MODEL_NAME`
  are set in `.env`, with `SUPPORT_MODEL_API_KEY` if the endpoint needs one, and the
  scripted model otherwise. `SUPPORT_MODEL_BASE_URL` is the address before
  `/v1/chat/completions`, as in `https://api.openai.com`. It does not send the trace
  header to the model endpoint, which may belong to someone else.
- The demo reads `.env` from the current folder when there is one; a variable set in
  the shell wins over the file. Its project is `support-assistant` when
  `LLM_OBS_PROJECT` is empty.
- The demo turns capture on when `LLM_OBS_CAPTURE_CONTENT` is empty, because every text
  in it is made up; `false` turns it off. It passes `mask_email_addresses` as the
  redaction function. That function shows where
  redaction goes. It does not detect personal data.
- The demo runs four requests and prints each answer with its trace id:

| Request | What it shows in Phoenix |
|---|---|
| A question about an order | A trace with a retrieval, a tool call and a model call |
| The same for the order with the slow lookup | A tool span that takes most of the trace's time |
| A question about an order that does not exist | A failed tool span, and an answer all the same |
| A refund over the limit, approved by staff, then rated "poor" by the customer | A wait span, the steps after it in the same trace, and the feedback on the request's span |
