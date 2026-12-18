# Build the LLM observability template

Status: in progress

## What and why

Build the first version of the template as `docs/SPEC.md` describes it: the library
that records a request's steps and sends them to Phoenix, feedback against a request, and
the support assistant that produces traces worth reading.

## Spec

The behaviour is in `docs/SPEC.md` and the three files of `docs/spec/`. The rules in
`docs/spec/rules.md` are what the build has to pass; each step below names the rules
its tests cover. Every test runs with the network blocked, with no key and with no
service running.

## Plan

Each step writes its tests first, then the code that passes them. A stage ends with all
checks passing, a review and a merge. A pull request has at most about 700 changed
lines, with lock files not counted.

| Step | Pull requests |
|---|---|
| 0.1 | 1 |
| 1.1 | 1 |
| 1.2 | 1 |
| 1.3 | 1 |
| 2.1 | 1 |
| 3.1 | 1 |
| 3.2 | 1 |
| 3.3 | 1 |
| 4.1 | 1 |
| 4.2 | 1 |
| 4.3 | 1 |

**Stage 0: finish starting the project**

- [x] 0.1 Create the Python project: `pyproject.toml`, the two empty packages
      `llm_observability` and `support_assistant`, `tests/`. Set up the checks, the
      hooks and the CI workflow, with the network blocked in tests. Add the community
      files and `.env.example`. See the `check` job pass once on GitHub. Delete the
      start instructions. Proof: rule 24's test passes, and `npm run check` and the
      CI job pass.

**Stage 1: one trace per request**

- [x] 1.1 `span_attribute_names.py`, `observability_settings.py`, `store.py`,
      `create_observability.py` and `observe_steps.py`: the settings, the `Store`
      type, the tracer provider, and the helpers for a request, a retrieval, a tool
      call and a model call without its text or tokens. Tests use a `Store`
      made of the in-memory exporter. Rules 1, 8, 13, 14, 18 and 19.
- [x] 1.2 `trace_headers.py`: reading an incoming header in `request`, and
      `outgoing_headers`. Rules 2, 3 and 4.
- [x] 1.3 `wait_on_person.py`: `begin_wait` and `finish_wait`, with the clock passed in
      by the test. Rules 5, 6 and 7.

**Stage 2: model calls and text**

- [x] 2.1 The token counts in `record_reply`, `capture_content.py`, `record_prompt`,
      the reply's text, and exception text on a failed span. Rules 9, 10, 11, 12
      and 15.

**Stage 3: the store**

- [x] 3.1 `phoenix_store.py`, the span side: the exporter's address and key, the
      project, the span kinds. An exporter that raises leaves a wrapped function's
      result unchanged. Rule 20 for spans, and the library part of rule 16.
- [x] 3.2 `feedback.py` and the feedback side of `phoenix_store.py`, against a mock
      transport. Rules 17, 21, 22 and 23, and rule 20 for feedback.
- [x] 3.3 A log handler that raises on the library's warnings changes nothing: the
      caller's exception, and feedback's false, reach the caller as before. Rules 8
      and 17.

**Stage 4: the example**

- [x] 4.1 `shop_data.py`, the scripted model and `answer_support_question.py` with
      `resume_after_approval`. Rules 16 and 27.
- [x] 4.2 The HTTP model, against a mock transport: the reply's text, model name and
      usage are read; a reply with no usage gives no counts; an error
      status raises and marks the model span failed. `run_demo.py`. Rule 26, and
      rule 15 for the model endpoint's key (2.1 tested the store's key).
- [ ] 4.3 `compose.yaml`, the README, the changelog. Then the run by hand below.
      Rule 25 holds throughout.

## The run by hand, in step 4.3

It is not part of CI. What was compared is written in the pull request.

1. Pick the Phoenix release to pin: the newest numbered release. Check that its
   configuration still has the two settings that turn off its assistant and its
   requests to the public internet.
2. Start the stack with no `.env` file, and open Phoenix's screen with no sign-in.
   Check that the screen shows no assistant.
3. Run the demo on the scripted model. In Phoenix, check each row of the table in
   `docs/spec/phoenix.md` and each row of the demo's table in
   `docs/spec/interfaces.md`: the four traces under the project, the span kinds, the
   token counts, the failed tool span, the wait span and what follows it, the
   prompt and reply with the email address masked, and the "poor" feedback.
4. Run the demo with capture off, and check that no prompt, reply or exception message
   is in Phoenix.
5. Stop Phoenix and run the demo: it prints four answers and no error reaches the
   caller.
6. Run one request against a real model endpoint, with a cheap small model, and
   compare the token counts in Phoenix with the endpoint's reply.
7. Fix a difference only in `span_attribute_names.py` or `phoenix_store.py`, and
   update `docs/spec/phoenix.md` in the same change.

## Open questions

None.

## Notes for the next session

The run by hand of Dec 18 2026, against Phoenix 23.1.0, passed points 1 to 5; the pull
request of step 4.3 says what was compared. Point 6, one request against a real model
endpoint, is still to do and needs a model endpoint's key.

`docs/spec/phoenix.md` holds what a running Phoenix showed.

The run by hand in step 4.3 checks that Phoenix takes an annotation with no `result`,
which is what feedback with only a correction sends.

Once the community files are on `main`, two settings are Abhy's, each asked before it
is changed: turn on private vulnerability reporting
(`gh api -X PUT "repos/{owner}/{repo}/private-vulnerability-reporting"`, then read it
back with `gh api`, which should print `"enabled": true`), since `SECURITY.md` and the
issue forms send reporters to it; and check that the repo's "Insights", "Community
standards" page ticks each file. GitHub notifies him of a security report only if he
watches the repo with "All activity", or "Custom" with "Security alerts".
