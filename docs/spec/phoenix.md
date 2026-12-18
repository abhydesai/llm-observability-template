# Phoenix

What the library relies on in Phoenix, the trace store. Everything here is used by
`llm_observability/phoenix_store.py` and by no other file.

## What was checked

Each point was checked on Dec 18 2026 against a running
`arizephoenix/phoenix:version-23.0.0`, by sending it spans and feedback and reading
back what it stored. The run by hand of the same day repeated the demo's checks against
`version-23.1.0`, the release `compose.yaml` pins, and added the last four rows.

| What the library relies on | What Phoenix did |
|---|---|
| Spans are taken over OTLP on HTTP at `/v1/traces`, on the port of the web screen | Yes |
| The resource attribute `openinference.project.name` picks the project | Yes; the project is made when the first span arrives |
| A model call sent with OpenTelemetry's GenAI attribute names is understood | Shown as an LLM span, with the model, the provider, the token counts and the messages |
| A tool call sent with GenAI names is understood | Shown as a TOOL span |
| A model call is priced from its model name and token counts | Yes, for a model in Phoenix's own price table (`gpt-4o` was); a model it does not know shows tokens and no cost |
| A request, a retrieval and a wait need a kind | Shown as UNKNOWN without `openinference.span.kind`, and as CHAIN or RETRIEVER with it |
| A span may arrive after its parent ended, with an earlier start time | Accepted, in the same trace |
| An exception event's message is kept | Yes |
| Feedback on a request's span is taken at `POST /v1/span_annotations?sync=true` | Yes, with a label, an explanation and metadata |
| Two requests in one trace, each with feedback on its own span | Both kept |
| The same call without `sync=true`, for a span Phoenix does not have | Answered with 200 and an empty list, so the caller is not told the span is missing |
| Feedback for a span Phoenix has not stored yet | Refused with 404; accepted a few seconds later |
| A second annotation of the same name on a span | Replaces the first |
| Sign-in | On by default; a call with no key gets 401 |
| A key sent as `Authorization: Bearer` | Accepted for spans and for feedback |
| Sign-in turned off with `PHOENIX_ENABLE_AUTH=false` | Spans and feedback are accepted with no key, and the web screen opens with no sign-in |
| Feedback with only a correction, sent with no `result` | Accepted |
| The assistant turned off with `PHOENIX_DISABLE_AGENT_ASSISTANT=true` | The screen's "Ask PXI" button is gone. The "Chat" page stays; it sends messages only through model providers someone has configured in Phoenix, and none is |
| A model call with capture off | No prompt or reply is stored. Phoenix adds `output.value` holding only the model's name |
| A model call to a real endpoint (`mistralai/mistral-5-nano` through OpenRouter) | The prompt, completion and total token counts are the endpoint's `usage`, 106, 187 and 293. The completion count includes the model's 155 reasoning tokens, as the endpoint gives it |

## What `phoenix_store.py` does with it

- **Exporter:** OpenTelemetry's OTLP exporter over HTTP, to `{store_url}/v1/traces`,
  with the bearer key when one is set.
- **Project:** `openinference.project.name` in the resource attributes.
- **Span kinds:** `openinference.span.kind` per kind of step, through
  `Store.step_attributes`:

| Step | Kind |
|---|---|
| Request | CHAIN |
| Retrieval | RETRIEVER |
| Wait on a person | CHAIN |
| Model call | none; Phoenix reads the GenAI names |
| Tool call | none; Phoenix reads the GenAI names |

- **Feedback:** one item in the `data` list of
  `POST {store_url}/v1/span_annotations?sync=true`: the request's `span_id`, `name`
  set to `human_feedback`, `annotator_kind` set to `HUMAN`, `result.label` for the
  rating, `result.explanation` for the note, `metadata.correction` for the
  correction, and no `result.score`.
- **A span not stored yet:** a 404 is tried again, five tries in all with one second
  between them, then given up. The caller of `record_feedback` waits for these tries.

## The local stack

`compose.yaml` starts one Phoenix container:

- the image pinned to one release, never `latest`;
- the port published on the developer's own machine only (`127.0.0.1`);
- a named volume for its database, so traces survive a restart; the README says how to
  delete them;
- sign-in off (`PHOENIX_ENABLE_AUTH=false`), so the stack and the demo start with no
  `.env` file and the web screen opens with no sign-in. The sign-in is to the team's
  own Phoenix and no account is made anywhere else. The README says that a deployed
  Phoenix keeps sign-in on, and that its key goes in `LLM_OBS_STORE_API_KEY`;
- Phoenix's own usage reporting turned off (`PHOENIX_TELEMETRY_ENABLED=false`);
- Phoenix's assistant turned off (`PHOENIX_DISABLE_AGENT_ASSISTANT=true`);
- Phoenix's requests to the public internet turned off
  (`PHOENIX_ALLOW_EXTERNAL_RESOURCES=false`).

Phoenix 23 starts an assistant of its own, with web access, and fetches web fonts and
model prices from the public internet. Its configuration file in releases 23.0.0 and
23.1.0 names the two settings above for turning these off, and Phoenix started with
both set. The run by hand of Dec 18 2026 found the assistant gone from the screen. A
deployed Phoenix sets the same two.

## Checking a new release

`compose.yaml` pins one release. Before pinning a newer one:

1. Check that its configuration still has the two settings that turn off its assistant
   and its requests to the public internet.
2. Start the stack with no `.env` file, and open Phoenix's screen with no sign-in.
   Check that the screen shows no assistant.
3. Run the demo on the scripted model. In Phoenix, check each row of the demo's table
   in `docs/spec/interfaces.md`: the four traces
   under the project, the span kinds, the token counts, the failed tool span, the wait
   span and what follows it, the prompt and reply with the email address masked, and
   the "poor" feedback.
4. Run the demo with capture off, and check that no prompt, reply or exception message
   is in Phoenix.
5. Run one request against a real model endpoint, with a cheap small model, and
   compare the token counts in Phoenix with the endpoint's reply.
6. Stop Phoenix and run the demo: it prints four answers and no error reaches the
   caller.

The rows of the table above that the demo does not reach, such as sign-in and feedback
with only a correction, are checked with requests of their own.

Fix a difference only in `span_attribute_names.py` or `phoenix_store.py`. Update the
table above in the same change.
