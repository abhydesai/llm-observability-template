"""Rules 16 and 27: the assistant's flow, and recording never changing its answer."""

from decimal import Decimal

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from llm_observability.create_observability import create_observability
from llm_observability.feedback import Feedback, RequestRef
from llm_observability.observability_settings import ObservabilitySettings
from llm_observability.observe_steps import Observability
from llm_observability.store import Store
from support_assistant.answer_support_question import (
    SupportAnswer,
    answer_support_question,
    resume_after_approval,
)
from support_assistant.chat_models import ScriptedChatModel
from support_assistant.shop_data import ORDERS, REFUND_LIMIT, find_policy, look_up_order
from tests.recording_store import BrokenExporter, FeedbackList, Recording, start_recording

CAPTURE_ON = ObservabilitySettings(project_name="shop", capture_content=True)
OVER_THE_LIMIT = "A-1003"
AT_THE_LIMIT = "A-1004"


def no_sleep(seconds: float) -> None:
    """The order system's delay, skipped."""


def ask(
    observability: Observability, question: str, order_id: str
) -> tuple[SupportAnswer, ScriptedChatModel]:
    model = ScriptedChatModel()
    answer = answer_support_question(
        question, order_id, observability=observability, model=model, sleep=no_sleep
    )
    return answer, model


def the_four_answers(observability: Observability) -> list[object]:
    """The demo's four requests, with the refund approved and rated "poor": each
    answer's text, whether it waits, and the prompts the model was sent.
    """
    seen: list[object] = []
    for order_id in ("A-1001", "A-1002", "A-9999"):
        answer, model = ask(observability, "Where is my order?", order_id)
        seen += [answer.text, answer.pending_refund is None, model.prompts]
    pending, model = ask(observability, "Can I get a refund?", OVER_THE_LIMIT)
    assert pending.pending_refund is not None
    approved = resume_after_approval(
        pending.pending_refund, True, observability=observability, model=model
    )
    observability.record_feedback(approved.request, Feedback(rating="poor"))
    return [*seen, pending.text, approved.text, approved.pending_refund, model.prompts]


def test_the_policy_note_is_the_one_sharing_the_most_words_with_the_question() -> None:
    assert find_policy("How do I get a refund?").startswith("Refunds:")
    assert find_policy("Where is my order, has it shipped?").startswith("Shipping:")


def test_the_slow_order_waits_through_the_sleep_it_is_given() -> None:
    pauses: list[float] = []
    assert look_up_order("A-1002", pauses.append).order_id == "A-1002"
    assert pauses == [ORDERS["A-1002"].lookup_delay_seconds]
    assert look_up_order("A-1001", pauses.append) and len(pauses) == 1


def test_a_question_gives_a_retrieval_a_tool_call_and_a_model_call_in_one_trace(
    recording: Recording,
) -> None:
    answer, _ = ask(recording.observability, "Where is my order?", "A-1001")
    spans = recording.spans()
    assert [s.name for s in spans] == [
        "find_policy",
        "execute_tool look_up_order",
        "chat scripted-model",
        "support_question",
    ]
    assert len({s.context.trace_id for s in spans}) == 1
    assert answer.request is not None and answer.pending_refund is None


def test_a_missing_order_fails_its_tool_span_and_still_gets_an_answer(
    recording: Recording,
) -> None:
    answer, model = ask(recording.observability, "Where is my order?", "A-9999")
    assert answer.text == model.text
    assert recording.span("execute_tool look_up_order").status.is_ok is False
    assert recording.span("support_question").status.is_unset
    assert "A-9999 was not found" in model.prompts[0][1]["content"]


def test_a_refund_over_the_limit_returns_a_pending_answer(recording: Recording) -> None:
    answer, _ = ask(recording.observability, "Can I get a refund?", OVER_THE_LIMIT)
    assert answer.pending_refund is not None
    assert answer.pending_refund.amount == ORDERS[OVER_THE_LIMIT].total > REFUND_LIMIT
    assert answer.pending_refund.request == answer.request
    events = recording.span("support_question").events
    assert [event.name for event in events] == ["wait started"]


def test_a_refund_at_the_limit_does_not_wait(recording: Recording) -> None:
    assert ORDERS[AT_THE_LIMIT].total == REFUND_LIMIT
    answer, model = ask(recording.observability, "Can I get a refund?", AT_THE_LIMIT)
    assert answer.pending_refund is None
    assert f"refund of {REFUND_LIMIT} is issued" in model.prompts[0][1]["content"]
    assert recording.span("support_question").events == ()


def test_after_approval_the_wait_and_the_steps_after_it_are_in_the_first_trace(
    recording: Recording,
) -> None:
    pending, model = ask(recording.observability, "Can I get a refund?", OVER_THE_LIMIT)
    assert pending.pending_refund is not None and pending.request is not None
    approved = resume_after_approval(
        pending.pending_refund, True, observability=recording.observability, model=model
    )
    assert approved.request == pending.request
    assert approved.pending_refund is None
    first_trace = int(pending.request.trace_id, 16)
    wait = recording.span("refund_approval")
    decision = recording.span("refund_decision")
    assert wait.context.trace_id == decision.context.trace_id == first_trace
    assert wait.parent is not None
    assert format(wait.parent.span_id, "016x") == pending.request.span_id
    assert decision.parent is not None
    assert decision.parent.span_id == wait.context.span_id
    after = [s for s in recording.spans() if s.parent == decision.context]
    assert [s.name for s in after] == ["find_policy", "chat scripted-model"]


def test_a_declined_refund_is_answered_as_declined(recording: Recording) -> None:
    pending, model = ask(recording.observability, "Can I get a refund?", OVER_THE_LIMIT)
    assert pending.pending_refund is not None
    resume_after_approval(
        pending.pending_refund, False, observability=recording.observability, model=model
    )
    assert "declined" in model.prompts[-1][1]["content"]


def raise_on_text(text: str) -> str:
    raise ValueError("the redaction function failed")


def raise_on_feedback(request: RequestRef, feedback: Feedback) -> None:
    raise ConnectionError("the feedback store is down")


class FeedbackStoreThatRaises:
    write_feedback = staticmethod(raise_on_feedback)


@pytest.mark.parametrize("broken", ["exporter", "redaction", "feedback store"])
def test_the_answers_are_the_same_when_recording_fails(broken: str) -> None:
    working = start_recording(CAPTURE_ON)
    expected = the_four_answers(working.observability)
    working.observability.shutdown()
    store = Store(
        span_exporter=BrokenExporter()
        if broken == "exporter"
        else InMemorySpanExporter(),
        resource_attributes={},
        step_attributes={},
        feedback_store=(
            FeedbackStoreThatRaises() if broken == "feedback store" else FeedbackList()
        ),
    )
    redact = raise_on_text if broken == "redaction" else str
    failing = create_observability(CAPTURE_ON, redact=redact, store=store)
    assert the_four_answers(failing) == expected
    failing.shutdown()


def test_the_prompt_holds_the_order_and_the_policy_note() -> None:
    recording = start_recording(CAPTURE_ON)
    _, model = ask(recording.observability, "Can I get a refund?", "A-1001")
    system, user = model.prompts[0]
    assert "Refunds:" in system["content"]
    assert f"total {Decimal('24.50')}" in user["content"]
    recording.observability.shutdown()


def test_only_the_word_refund_asks_for_a_refund(recording: Recording) -> None:
    answer, model = ask(recording.observability, "Is this refundable?", OVER_THE_LIMIT)
    assert answer.pending_refund is None
    assert "refund of" not in model.prompts[0][1]["content"]


def test_an_order_field_that_is_not_an_order_id_is_kept_off_the_span(
    recording: Recording,
) -> None:
    ask(recording.observability, "Where is my order?", "jane@example.com")
    ask(recording.observability, "Where is my order?", "A-9999")
    first, second = [s for s in recording.spans() if s.name == "support_question"]
    assert "shop.order_id" not in (first.attributes or {})
    assert (second.attributes or {})["shop.order_id"] == "A-9999"
