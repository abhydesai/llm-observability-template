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
out and where each would attach. It is not built yet. `docs/SPEC.md` says how it works,
and `docs/work/build-llm-observability.md` is the plan it is built from.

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
