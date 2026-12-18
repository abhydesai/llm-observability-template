"""Rules 5, 6 and 7: a wait on a person, saved and recorded when the person answers."""

import json
from collections.abc import Iterator
from dataclasses import asdict

import pytest

from llm_observability.wait_on_person import PendingWait
from tests.recording_store import Recording, parent_span_id, start_recording


class SetClock:
    """A clock the test sets by hand, in nanoseconds."""

    def __init__(self, now: int) -> None:
        self.now = now

    def __call__(self) -> int:
        return self.now


@pytest.fixture
def clock() -> SetClock:
    return SetClock(now=1_000)


@pytest.fixture
def timed(clock: SetClock) -> Iterator[Recording]:
    started = start_recording(clock_unix_nano=clock)
    yield started
    started.observability.shutdown()


@pytest.mark.parametrize("traceparent", [f"00-{'a' * 32}-{'b' * 16}-01", None])
def test_a_pending_wait_is_the_same_after_a_trip_through_json(
    traceparent: str | None,
) -> None:
    pending = PendingWait("staff approval", traceparent, 1_766_000_000_123_456_789)
    assert PendingWait(**json.loads(json.dumps(asdict(pending)))) == pending


def test_the_wait_is_one_span_in_the_first_trace_from_the_saved_time_to_now(
    timed: Recording, clock: SetClock
) -> None:
    observability = timed.observability
    with observability.request("ask"):
        pending = observability.begin_wait("staff approval")
    clock.now = 9_000  # the staff member answers later, in another process maybe
    headers = observability.finish_wait(pending)
    with (
        observability.request("after approval", incoming_headers=headers),
        observability.tool_call("issue_refund"),
    ):
        pass
    ask = timed.span("ask")
    wait = timed.span("staff approval")
    after = timed.span("after approval")
    refund = timed.span("execute_tool issue_refund")
    assert wait.context.trace_id == ask.context.trace_id
    assert parent_span_id(wait) == ask.context.span_id
    assert (wait.start_time, wait.end_time) == (1_000, 9_000)
    assert wait.attributes["llm_observability.step"] == "wait_on_person"
    assert wait.attributes["made_up.kind"] == "WAIT_KIND"
    assert after.context.trace_id == refund.context.trace_id == ask.context.trace_id
    assert parent_span_id(after) == wait.context.span_id
    assert parent_span_id(refund) == after.context.span_id


def test_beginning_a_wait_marks_it_on_the_span_it_was_begun_in(
    timed: Recording,
) -> None:
    with (
        timed.observability.request("ask"),
        timed.observability.tool_call("check_refund"),
    ):
        pending = timed.observability.begin_wait("staff approval")
    check = timed.span("execute_tool check_refund")
    assert [event.name for event in check.events] == ["wait started"]
    assert check.events[0].attributes == {"wait.name": "staff approval"}
    assert pending.started_at_unix_nano == check.events[0].timestamp == 1_000
    headers = timed.observability.finish_wait(pending)
    wait = timed.span("staff approval")
    assert parent_span_id(wait) == check.context.span_id
    assert headers["traceparent"].split("-")[2] == format(wait.context.span_id, "016x")


def test_a_clock_that_went_backwards_ends_the_wait_at_its_start(
    timed: Recording, clock: SetClock
) -> None:
    with timed.observability.request("ask"):
        pending = timed.observability.begin_wait("staff approval")
    clock.now = 400
    timed.observability.finish_wait(pending)
    wait = timed.span("staff approval")
    assert (wait.start_time, wait.end_time) == (1_000, 1_000)


@pytest.mark.parametrize("traceparent", [None, "", "not a header", f"00-{'0' * 32}-x-01"])
def test_a_wait_with_no_header_or_an_unreadable_one_starts_a_new_trace(
    timed: Recording, traceparent: str | None
) -> None:
    pending = PendingWait("staff approval", traceparent, 1_000)
    with timed.observability.request("unrelated"):
        headers = timed.observability.finish_wait(pending)
    wait = timed.span("staff approval")
    assert wait.parent is None
    assert wait.context.trace_id != timed.span("unrelated").context.trace_id
    assert headers["traceparent"].split("-")[1] == format(wait.context.trace_id, "032x")


def test_a_wait_begun_outside_any_request_saves_no_header(timed: Recording) -> None:
    assert timed.observability.begin_wait("staff approval").traceparent is None
