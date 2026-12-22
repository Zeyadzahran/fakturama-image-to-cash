from pathlib import Path

import pytest

from image_to_cash.order.model import Order

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def order() -> Order:
    return Order.model_validate_json((FIXTURES / "sample_order.json").read_text())
