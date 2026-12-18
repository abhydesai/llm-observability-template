# Rules

What the system must hold. Each rule has a test. The tests collect spans with
OpenTelemetry's in-memory exporter, answer HTTP calls with `httpx.MockTransport`, call
`flush()` before reading, and never sleep. `pytest-socket` fails any test that opens a
network connection.

## Traces

1. Every step opened inside a request has the request's trace id, and its parent is
   the step it was opened under. This holds for requests running at the same time.
2. A request given a valid `traceparent`, in any letter case of the header's name,
   continues that trace under that parent. A missing or malformed header starts a new
   trace and raises nothing.
3. A request whose incoming header says "not sampled" is still recorded.
4. `outgoing_headers()` names the current span, returns an empty mapping outside any
   span, and never holds baggage.
5. A `PendingWait` is the same after it is written to JSON and read back.
6. `finish_wait` records one span in the original trace, under the span `begin_wait`
   was called in, that starts at the saved time and ends no earlier. A request opened
   with the headers it returns is that span's child.
7. A `PendingWait` with no header, or with one that cannot be read, gives a new trace
   and raises nothing.
8. A step is failed exactly when an exception leaves its helper, and the same
   exception object reaches the caller.

## Tokens

9. Token counts are recorded as given, with capture off as well as on. No span has a
   cost attribute.

## Text

10. With capture off, a marker string placed in a prompt, a reply and an exception's
    message appears nowhere in any exported span: not in an attribute, an event or a
    status.
11. With capture on, the recorded text is the redaction function's output, and the raw
    text appears nowhere.
12. When the redaction function raises or returns something that is not a string, the
    text is not recorded, the span carries `llm_observability.content_dropped`, the
    rest of the span is recorded, and the log line holds neither the text nor the
    exception's message.
13. Only the exact value `true` in `LLM_OBS_CAPTURE_CONTENT` turns capture on.
14. Caller attributes appear unchanged on the request span and on no other span.
15. No span holds the store's key or a model endpoint's key.

## Recording never changes the answer

16. The example returns the same answer text as with recording working when the
    exporter raises, when the redaction function raises and when the feedback store
    raises.
17. `record_feedback` returns false and raises nothing on a store error, a timeout, a
    missing request reference and a reference with a malformed id.

## The store

18. Every exported span's resource names the configured project.
19. Each kind of step carries the attributes the store gives for it.
20. With a store key set, the span exporter and the feedback call both send it as a
    bearer key. With none set, neither sends an authorization header.
21. `record_feedback` sends one annotation for the request's span id, with a human
    annotator kind, the rating as its label, the note as its explanation, the
    correction in its metadata, and no score.
22. The correction and the note are redacted with capture off as well as on. A text
    the redaction function fails on is left out, and with nothing left no call is
    made.
23. When Phoenix answers that it does not have the span yet, the feedback call is
    tried again a set number of times, with the pause between tries passed in by the
    test. It returns false after the last one.

## The repo

24. No module in `llm_observability` imports `support_assistant`.
25. The test suite opens no network connection and passes with no key set and no
    service running.
26. The demo on the scripted model, with an exporter that raises, completes and
    returns four trace ids.
27. In the demo: the request for a missing order has a failed tool span and still
    returns an answer; the refund over the limit returns a pending answer; after
    approval the wait span and the steps after it carry the first request's trace id;
    the answer after approval carries the first request's reference; a refund at the
    limit does not wait.
