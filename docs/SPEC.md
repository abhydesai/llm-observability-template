# Spec

How the whole app works. Update it in the same change that alters how the app works.

## Keeping this file short

This file stays an overview that can be read in one sitting. When a section grows past
about a page, move its detail to `docs/spec/<area>.md` and leave here a short summary with
a link to that file. A reader starts here and opens only the area files the task needs.

## What each section holds

- "What the app does": what the app is, who it is for and what it does for them.
- "How it works": the main parts of the app and how they connect, with an architecture
  diagram of the app whose file is in `docs/images/`.
- "Areas": one entry per area, with a short summary and a link to its file in
  `docs/spec/` if it has one.

## What the app does

`llm-observability-template` lets a team see what its LLM application did on a request.
On one request an application calls a model, and may search documents, call tools and
wait on a person. When an answer is slow, costly or wrong, the team has to find which
of those steps caused it.

The project is a small Python library and an example application. The library does six
things:

- It records each step of a request as a span: the request, a model call, a retrieval,
  a tool call and a wait on a person. A span holds a step's start, its end and whether
  it failed. The spans of one request form one trace.
- It keeps one trace when a request crosses to another service or waits on a person.
- It records the model's name and the token counts of each model call. Phoenix works
  out the cost from them with its own price table.
- It records prompts, replies and exception text only when a setting is on, and only
  after a redaction function has seen them. The setting is off by default, because
  this text holds personal data.
- It sends the spans to a trace store the team hosts. The store is
  [Phoenix](https://github.com/Arize-ai/phoenix), started on the developer's machine
  by a Compose file. Nothing is sent to a hosted platform.
- It records what a person said about one answer (a rating, a correction or a note)
  against the request that gave that answer.

The library writes no trace store and no screen. Phoenix's own web screen is where a
developer lists traces, filters them and opens one to read its steps.

Recording never changes the application's answer. A store that is down or a redaction
function that fails loses a record and nothing else.

The example is a support assistant for a made-up shop. It exists to produce traces
worth reading and is kept small.

The project is a template. Someone starts from it and changes it for their own
application, so it builds little, puts each part that differs between uses behind a
swap point, and lists what it leaves out and where each would attach. A swap point is a
part with one built choice that someone starting from the template is likely to
replace.

## What is built

Update this section in the change that builds a part.

- Built: the settings, the `Store` type, the tracer provider, and the helpers for a
  request, a retrieval, a tool call and a model call. The trace headers and the wait on
  a person. The token counts, and the prompt, reply and exception text through the
  capture setting and the redaction function. `phoenix_store.py`: the exporter, the
  project, the span kinds and the feedback call. Feedback against a request. The
  example: the shop data, the scripted and HTTP models, the assistant's flow and the
  demo. The local stack.
- Not checked yet: one request against a real model endpoint, the sixth point of the
  run by hand. The build plan is `docs/work/build-llm-observability.md`.

## How it works

![The application calls the library's helpers; the library sends spans and feedback to Phoenix](images/architecture.svg)

The application creates one `Observability` object when it starts and wraps its steps
in the object's helpers. Each helper opens a span on the library's own OpenTelemetry
tracer provider. OpenTelemetry's context makes a new span the child of the span it was
opened under, so the spans of a request form a tree. A batch processor sends finished
spans to the store in the background, and the request never waits on the store.

The path of one request in the example, "Where is order A-1003, and can I get a
refund?":

1. `request` opens the first span. An incoming `traceparent` header continues the
   caller's trace; without one a new trace starts.
2. `retrieval` wraps the search of the shop's policy notes.
3. `tool_call` wraps the order lookup. An order that is not found raises; the span is
   marked failed, the exception leaves the helper unchanged, and the assistant answers
   without the order.
4. `model_call` wraps the call to the model. The assistant hands the prompt, the reply
   and the token counts to the span. Token counts are always recorded, and the prompt and
   reply only through the capture setting and the redaction function.
5. A refund over the shop's limit needs a staff member's approval. `begin_wait` returns
   a small record holding the trace header and the time. The assistant keeps it with
   the pending task and returns.
6. When the staff member answers, `finish_wait` records the wait as a span from the
   saved time to now, in the same trace. The steps that follow are opened under it.
7. Later, `record_feedback` writes the customer's rating against the request, which
   the answer named with a small reference: the trace id and the request's span id.
8. The developer opens Phoenix, picks the project and reads the trace.

### Swap points

| Part | What is built | How it is replaced |
|---|---|---|
| The store | `phoenix_store.py`: the exporter, the project, the span kinds Phoenix shows, the feedback call | Another `Store` passed to `create_observability` |
| Redaction | None in the library; the application passes its own function | The `redact` argument |
| The example's model | A scripted model, and one that calls an HTTP endpoint in the OpenAI chat format | Another `ChatModel` |

All knowledge of Phoenix is in `phoenix_store.py`. All span attribute names are in
`span_attribute_names.py`.

## Features

| Feature | What it does |
|---|---|
| Span helpers | One helper each for a request, a model call, a retrieval, a tool call and a wait on a person. Each records its timing and whether it failed. |
| One trace per request | Every step of a request shares one trace, with the step it was opened under as its parent. |
| A trace across services | The trace id is read from an incoming `traceparent` header and written to an outgoing one. |
| A trace across a wait | The header is saved with a pending task and read again when a person answers. |
| Tokens | The model's name and the token counts from the provider's reply, on each model call. |
| Capture setting | Prompts, replies and exception text are recorded only when the setting is on. It is off by default. |
| Redaction | Recorded text passes through the application's redaction function first. If the function fails, that text is not recorded. |
| Export to the store | Spans are sent over OTLP, the OpenTelemetry wire format, to Phoenix. |
| Feedback | A rating, a correction or a note is recorded against one request, as a Phoenix annotation on the request's span. Nothing is scored. |
| Projects and customers | A setting names the Phoenix project. The request helper takes the caller's own attributes, such as a customer id. |
| Example application | The support assistant, on a scripted model in the tests and on a real model endpoint by hand. |
| Local stack | A Compose file that starts Phoenix on the developer's machine, with sign-in off. |

## Not built, and where each attaches

| Feature | Where it attaches |
|---|---|
| A trace store or a screen of the template's own | Phoenix |
| Dashboards, search and alerts | Phoenix |
| Sampling | The tracer provider's sampler in `create_observability.py`; an OpenTelemetry Collector placed before the store for sampling decided after a trace ends |
| Automatic instrumentation of client libraries | Registered on the `Observability` object's tracer provider |
| Streaming and time to first token | The model call helper |
| Scoring of live traces | A job that reads Phoenix and writes annotations, in an evaluation harness |
| Prompt versions and sessions | Attributes on the request and the model call |
| Export of traces to evaluation cases | Phoenix's dataset feature |
| Keeping one customer's traces from another's readers | Phoenix: a project per customer, with its access rules |
| Metrics and logs | A meter provider and a log bridge beside the tracer provider |
| Detection of personal data | The redaction function |
| Who may read which traces, and how long they are kept | Phoenix |
| The cost of a model call | Phoenix, which prices a model call from the model's name and token counts with its own price table. A model Phoenix does not know shows no cost until a price for it is added to that table |
| An HTTP endpoint for feedback | The application's own handler, calling `record_feedback` |
| Text on retrieval and tool spans (queries, documents, arguments, results) | New methods on the step handle that go through `capture_content.py` |
| Stack traces on failed spans | The failure recorder in `observe_steps.py`, through `capture_content.py` |
| Several feedback records on one request | The `identifier` field of the annotation, in `phoenix_store.py` |
| Feedback on a step other than the request | The same call with that step's span id, in `phoenix_store.py` |
| Keeping spans while the store is down | A Collector with a queue, placed before the store |
| A durable store of pending waits | The application's own task store; the wait record is plain data |
| A production Phoenix (database, backups, TLS) | The team's infrastructure; the Compose file is for one machine |

## Areas

- [Interfaces](spec/interfaces.md): the settings, the types, the functions of the
  library and of the example, and the span attributes.
- [Rules](spec/rules.md): what the system must hold, each rule checkable by a test.
- [Phoenix](spec/phoenix.md): what the library relies on in Phoenix, how each point was
  checked against a running Phoenix, and how a new release is checked.
