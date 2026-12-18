# Tech stack

The main technology choices for this repo: one line per choice, saying what it is and why
it was chosen, for example the language and framework of the frontend and of the backend,
the database, and where the app is hosted. The dependency files list every package, so
this file lists only the choices a change should not go against. The test, lint and format
tools are in `docs/agents/CHECKS.md`.

Update it in the same change that adds or replaces a choice.

## Choices

- **Python 3.12, with uv:** the language of the template set.
- **OpenTelemetry's Python SDK:** the standard tracing library. It supplies spans,
  parents, the batch processor and the `traceparent` header, so none is rebuilt. Not a
  store's own SDK, which would tie the application's code to one store.
- **OpenTelemetry's OTLP exporter over HTTP:** the wire format Phoenix takes. Not the
  gRPC exporter, which needs a compiled package.
- **OpenTelemetry's GenAI attribute names:** the names for model calls and tool calls
  that stores read. Not OpenInference's names, which belong to Phoenix; the one
  attribute Phoenix needs beyond them is written by `phoenix_store.py`.
- **Phoenix, self-hosted in one container:** the trace store and its screen. Free to
  use and to host under the Elastic License 2.0. Chosen over Langfuse, which needs six
  services, and over Jaeger, which has no feedback and no views for model calls. No
  hosted platform is used, because traces hold personal data.
- **Docker Compose:** starts Phoenix on the developer's machine with one command.
- **httpx:** one HTTP client for the feedback call and the example's model call. Its
  mock transport tests both with no network. Not Phoenix's client package and not a
  model provider's SDK, each of which is far more than one POST needs.
- **pytest-socket:** makes "the tests open no network connection" a failing check.
- **No agent or pipeline framework:** the helpers are plain functions on one object.
- **The checks:** ruff, ty, pytest with coverage, gitleaks and lefthook, run through
  `npm run check`, as `docs/agents/CHECKS.md` describes for the Python half. The repo
  has no frontend.
