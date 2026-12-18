# LLM Observability Template

A small Python library, with an example application, for seeing what an LLM application
did on a request. On one request an application calls a model, and may search
documents, call tools and wait on a person. The library records each of those steps and
sends the record to a trace store the team hosts, so that when an answer is slow,
costly or wrong, a developer can open the request and find the step that caused it.

The trace store is [Phoenix](https://github.com/Arize-ai/phoenix), started on the
developer's machine by a Compose file. Phoenix's own web screen is where traces are
listed, filtered and read. Nothing is sent to a hosted platform, and running Phoenix
needs no account with its maker.

The project is a template: a small working project to start from. It builds little,
puts each part that differs between uses behind a swap point, and lists what it leaves
out and where each would attach. `docs/SPEC.md` says how it works.

## What the library does

![The application calls the library's helpers; the library sends spans and feedback to Phoenix](docs/images/architecture.svg)

- It records each step of a request as a span: the request, a model call, a retrieval,
  a tool call and a wait on a person. The spans of one request form one trace.
- It keeps one trace when a request crosses to another service or waits on a person.
- It records the model's name and the token counts of each model call. Phoenix works
  out the cost from them.
- It records prompts, replies and exception text only when a setting is on, and only
  after the application's redaction function has seen them. The setting is off by
  default, because this text holds personal data.
- It records what a person said about one answer (a rating, a correction or a note)
  against the request that gave that answer.

Recording never changes the application's answer.

The example is a support assistant for a made-up shop. Its demo runs a few requests, so
that there are traces to read in Phoenix.

## Run the demo

You need Docker, curl and [uv](https://docs.astral.sh/uv/).

```sh
docker compose up -d      # Phoenix at http://localhost:6006, with no sign-in
uv sync
curl -sf -o /dev/null --retry 60 --retry-delay 1 --retry-all-errors localhost:6006/healthz
uv run python -m support_assistant.run_demo
```

The `curl` line waits up to a minute for Phoenix to answer, since `docker compose up -d`
returns before Phoenix is ready. If it gives up, `docker compose logs phoenix` says why.
The demo prints four answers and their trace ids. Open http://localhost:6006, pick the
project `support-assistant` and read the traces:

| Request | What it shows in Phoenix |
|---|---|
| A question about an order | A trace with a retrieval, a tool call and a model call |
| The same for the order with the slow lookup | A tool span that takes most of the trace's time |
| A question about an order that does not exist | A failed tool span, and an answer all the same |
| A refund over the limit, approved by staff, then rated "poor" by the customer | A wait span, the steps after it in the same trace, and the feedback on the request's span |

The demo needs no settings. It uses a scripted model, and records prompts and replies
because every text in it is made up. To call a real model, copy `.env.example` to `.env`
and set `SUPPORT_MODEL_BASE_URL` and `SUPPORT_MODEL_NAME`, with `SUPPORT_MODEL_API_KEY`
if the endpoint needs one.

Traces are kept in a Docker volume and survive a restart. `docker compose down -v`
stops Phoenix and deletes them.

## Use the library

Create one `Observability` object when the application starts, and wrap each step:

```python
import os

from llm_observability.create_observability import create_observability
from llm_observability.observability_settings import load_settings_from_environment

observability = create_observability(
    load_settings_from_environment(os.environ), redact=my_redaction_function
)

with observability.request("support_question", attributes={"customer.id": "c-42"}):
    with observability.retrieval("find_policy"):
        policy = find_policy(question)
    with observability.model_call(provider="openai", model="gpt-4o-mini") as call:
        call.record_prompt(messages)
        reply = client.complete(messages)
        call.record_reply(
            reply.text,
            model=reply.model,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
        )
```

`support_assistant/answer_support_question.py` shows every helper and the wait on a
person, and `support_assistant/run_demo.py` records feedback. The settings are in `.env.example`:

| Variable | What it sets |
|---|---|
| `LLM_OBS_PROJECT` | The Phoenix project the traces go to; required |
| `LLM_OBS_STORE_URL` | Where Phoenix is; `http://localhost:6006` when empty |
| `LLM_OBS_STORE_API_KEY` | Phoenix's key, sent as a bearer key |
| `LLM_OBS_CAPTURE_CONTENT` | Only `true` records prompts, replies and exception text |

Put ids, names and numbers in a request's attributes, never a user's text: attributes
are recorded as given, with no redaction.

The local stack has sign-in off. A deployed Phoenix keeps sign-in on, and its key goes
in `LLM_OBS_STORE_API_KEY`.

## Swap points

A swap point is a part with one built choice that someone starting from the template is
likely to replace.

| Swap point | What is built |
|---|---|
| The store | Phoenix, in one file of the library |
| Redaction | None in the library; the application passes its own function |
| The example's model | A scripted model, and one that calls an HTTP endpoint in the OpenAI chat format |

What the template leaves out, such as sampling, streaming and the cost of a model call,
is listed with where each would attach in the
["Not built" table of `docs/SPEC.md`](docs/SPEC.md#not-built-and-where-each-attaches).

## Documents

| File | What it holds |
|---|---|
| `docs/SPEC.md` | How the library and the example work, what is built and what is not |
| `docs/spec/interfaces.md` | The files, the settings, the types and the functions |
| `docs/spec/rules.md` | The rules the tests check |
| `docs/spec/phoenix.md` | What the library relies on in Phoenix, and the local stack |
| `docs/TECH_STACK.md` | The main technology choices |
| `docs/DECISIONS.md` | What was decided, and what was not built |
| `docs/work/` | The work in progress |
| `AGENTS.md` | The instructions a coding agent follows in this repo |
| `CHANGELOG.md` | What changed in each version |

## License

MIT. See `LICENSE`. Phoenix is not part of this repo and has a license of its own, the
Elastic License 2.0.
