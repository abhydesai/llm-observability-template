"""The made-up shop's policy notes and orders, and how the assistant reads them."""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

# A refund above this needs a staff member's approval; one at it does not.
REFUND_LIMIT = Decimal("100.00")

POLICY_NOTES = (
    (
        "Shipping: orders ship within two working days and arrive within a week. Where "
        "is an order: the tracking link is in the confirmation email."
    ),
    (
        "Refunds: an order can be refunded within 30 days of delivery. A refund over "
        "the shop's limit needs a staff member's approval."
    ),
    (
        "Returns: an item is returned in its original packaging, with the order number "
        "written on the parcel."
    ),
)


@dataclass(frozen=True)
class Order:
    """One order, as the shop's order system holds it."""

    order_id: str
    status: str
    total: Decimal
    customer_email: str
    lookup_delay_seconds: float = 0.0  # the order system is slow for this one


ORDERS = {
    order.order_id: order
    for order in (
        Order("A-1001", "delivered", Decimal("24.50"), "sam@example.com"),
        Order("A-1002", "shipped", Decimal("61.00"), "lee@example.com", 2.0),
        Order("A-1003", "delivered", Decimal("240.00"), "jane@example.com"),
        Order("A-1004", "delivered", Decimal("100.00"), "kim@example.com"),
    )
}


# What the shop's order ids look like, as in A-1001.
ORDER_ID_FORMAT = re.compile(r"[A-Z]-[0-9]{4}")


class OrderNotFound(LookupError):
    """No order has the id asked for."""


def find_policy(question: str) -> str:
    """The note sharing the most words with the question; the first on a tie."""
    asked = words(question)
    return max(POLICY_NOTES, key=lambda note: len(asked & words(note)))


def look_up_order(order_id: str, sleep: Callable[[float], None] = time.sleep) -> Order:
    """The order with that id, after the order system's delay for it. The id is
    matched exactly, with no trimming or change of case.
    """
    order = ORDERS.get(order_id)
    if order is None:
        raise OrderNotFound(order_id)
    if order.lookup_delay_seconds:
        sleep(order.lookup_delay_seconds)
    return order


def words(text: str) -> set[str]:
    """The lowercase ASCII words of a text: a rough match for the example, not a
    tokenizer.
    """
    return set(re.findall(r"[a-z0-9]+", text.lower()))
