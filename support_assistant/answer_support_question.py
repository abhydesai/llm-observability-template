"""The assistant's flow: one request per question, and one more after a staff decision."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from llm_observability.feedback import RequestRef
from llm_observability.observe_steps import ChatMessage, Observability
from llm_observability.wait_on_person import PendingWait
from support_assistant.chat_models import ChatModel
from support_assistant.shop_data import (
    ORDER_ID_FORMAT,
    REFUND_LIMIT,
    Order,
    OrderNotFound,
    find_policy,
    look_up_order,
    words,
)

INSTRUCTIONS = (
    "You answer a customer of a small online shop. Use only the policy note and the "
    "order facts you are given, and say so when an order was not found."
)


@dataclass(frozen=True)
class PendingRefund:
    """A refund waiting on a staff member, kept with the task until they answer."""

    order_id: str
    amount: Decimal
    wait: PendingWait
    request: (
        RequestRef | None
    )  # the first request; the answer after the wait is its answer


@dataclass(frozen=True)
class SupportAnswer:
    """What the customer is told, and what their feedback on it names."""

    text: str
    request: RequestRef | None  # passed to `record_feedback` with the customer's rating
    pending_refund: PendingRefund | None


def answer_support_question(
    question: str,
    order_id: str,
    *,
    observability: Observability,
    model: ChatModel,
    sleep: Callable[[float], None] = time.sleep,
) -> SupportAnswer:
    """Answers one question about one order. A refund over the limit waits on staff.

    `sleep` is the order system's delay; a test passes its own.
    """
    # Caller attributes skip redaction, so a field the customer typed goes on the
    # span only when it has the shape of an order id.
    attributes = (
        {"shop.order_id": order_id} if ORDER_ID_FORMAT.fullmatch(order_id) else {}
    )
    with observability.request("support_question", attributes=attributes) as request:
        with observability.retrieval("find_policy"):
            policy = find_policy(question)
        order = order_or_none(order_id, observability, sleep)
        refund = refund_asked(question, order)
        needs_approval = refund is not None and refund > REFUND_LIMIT
        facts = order_facts(order_id, order)
        if refund is not None:
            outcome = "needs a staff member's approval" if needs_approval else "is issued"
            facts += f" A refund of {refund} {outcome}."
        text = ask_model(observability, model, policy, f"{question}\n\n{facts}")
        pending = None
        if refund is not None and needs_approval:
            wait = observability.begin_wait("refund_approval")
            pending = PendingRefund(order_id, refund, wait, request.request_ref)
    return SupportAnswer(text, request.request_ref, pending)


def resume_after_approval(
    pending: PendingRefund,
    approved: bool,
    *,
    observability: Observability,
    model: ChatModel,
) -> SupportAnswer:
    """Records the wait and answers the staff decision, in the first request's trace.

    The answer carries the first request's reference, so feedback on it lands there.
    """
    headers = observability.finish_wait(pending.wait)
    with observability.request("refund_decision", incoming_headers=headers):
        decision = "approved and issued" if approved else "declined by staff"
        facts = f"The refund of {pending.amount} for order {pending.order_id} was "
        with observability.retrieval("find_policy"):
            policy = find_policy("refund")
        text = ask_model(
            observability,
            model,
            policy,
            f"Tell the customer the outcome. {facts}{decision}.",
        )
    return SupportAnswer(text, pending.request, None)


def order_or_none(
    order_id: str, observability: Observability, sleep: Callable[[float], None]
) -> Order | None:
    """The order, or None when it does not exist; the tool span is failed then. Any
    other exception from the lookup goes on to the caller.
    """
    try:
        with observability.tool_call("look_up_order"):
            return look_up_order(order_id, sleep)
    except OrderNotFound:
        return None


def refund_asked(question: str, order: Order | None) -> Decimal | None:
    """The order's total when the question asks for a refund of a found order.

    A search for the word "refund", enough for the example; it does not read what the
    customer meant.
    """
    if order is None or "refund" not in words(question):
        return None
    return order.total


def order_facts(order_id: str, order: Order | None) -> str:
    """The order as the model is told it."""
    if order is None:
        return f"Order {order_id} was not found."
    return (
        f"Order {order.order_id} is {order.status}, total {order.total}, "
        f"customer email {order.customer_email}."
    )


def ask_model(
    observability: Observability, model: ChatModel, policy: str, user_text: str
) -> str:
    """Calls the model under a model span, recording the prompt, reply and counts."""
    messages: list[ChatMessage] = [
        {"role": "system", "content": f"{INSTRUCTIONS}\n\nPolicy note: {policy}"},
        {"role": "user", "content": user_text},
    ]
    with observability.model_call(provider=model.provider, model=model.model) as call:
        call.record_prompt(messages)
        reply = model.complete(messages)
        call.record_reply(
            reply.text,
            model=reply.model,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
        )
    return reply.text
