from decimal import Decimal

import pytest
from pydantic import ValidationError

from image_to_cash.order.model import Order


def test_sample_order_loads_money_as_exact_decimals(order):
    assert order.items[0].unit_net == Decimal("250.00")
    assert order.gross_total == Decimal("678.30")
    assert order.paid


@pytest.mark.parametrize(
    "change",
    [
        {"items": []},
        {"phone": None},
        {"company": "  "},
        {"gross_total": "1e30"},
        {"net_total": "-570.00"},
    ],
    ids=["no items", "unreadable phone", "empty company", "absurd total", "negative total"],
)
def test_unreadable_or_impossible_values_are_rejected(order, change):
    with pytest.raises(ValidationError):
        Order.model_validate(order.model_dump() | change)
