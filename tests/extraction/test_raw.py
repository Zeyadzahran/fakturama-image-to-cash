from decimal import Decimal
from pathlib import Path

import pytest

from image_to_cash.errors import ManualReview
from image_to_cash.extraction.raw import RawOrder, money, percent, to_order
from image_to_cash.order.checks import check


def test_recorded_gemini_output_becomes_the_sample_order(raw, order):
    assert to_order(raw) == order


def test_every_unreadable_value_is_named(raw):
    raw.phone = None
    raw.billing.zip = None
    raw.items[1].vat = None

    with pytest.raises(ManualReview, match=r"unreadable: phone, billing.zip, items\[2\].vat"):
        to_order(raw)


def test_unpaid_order_may_have_no_payment_date(raw):
    raw.paid_status = "UNPAID"
    raw.payment_date = None

    assert to_order(raw).payment_date is None


@pytest.mark.parametrize(
    ("contact", "first", "last"),
    [("Marta Klein", "Marta", "Klein"), ("Anna Maria Schmidt", "Anna", "Maria Schmidt")],
)
def test_contact_name_splits_at_the_first_space(raw, contact, first, last):
    raw.contact_name = contact

    order = to_order(raw)
    assert (order.first_name, order.last_name) == (first, last)


def test_spaces_around_values_are_ignored(raw):
    raw = RawOrder.model_validate(raw.model_dump() | {"contact_name": " Marta Klein "})

    assert to_order(raw).first_name == "Marta"


def test_contact_without_last_name_stops(raw):
    raw.contact_name = "Marta"

    with pytest.raises(ManualReview, match="last_name"):
        to_order(raw)


@pytest.mark.parametrize(
    ("text", "amount"),
    [("EUR 570.00", "570.00"), ("EUR570.00", "570.00"), ("1,234.50", "1234.50"), ("0.53", "0.53")],
)
def test_money_formats_that_are_read(text, amount):
    assert money(text, "EUR") == amount


@pytest.mark.parametrize("text", ["1.234,50", "570", "570,00", "EUR 570.0", "12,34.00"])
def test_money_formats_that_stop(text):
    with pytest.raises(ValueError, match="cannot read the amount"):
        money(text, "EUR")


def test_amount_in_another_currency_stops(raw):
    raw.gross_total = "USD 678.30"

    with pytest.raises(ManualReview, match="'USD 678.30' is not in the order currency EUR"):
        to_order(raw)


@pytest.mark.parametrize(("text", "number"), [("10%", "10"), ("0%", "0"), ("7.5 %", "7.5")])
def test_percentages_that_are_read(text, number):
    assert percent(text) == number


def test_percentage_without_sign_stops(raw):
    raw.items[0].discount = "10"

    with pytest.raises(ManualReview, match="cannot read the percentage '10'"):
        to_order(raw)


def test_impossible_value_stops_with_its_path(raw):
    raw.items[0].quantity = "0"

    with pytest.raises(ManualReview, match=r"items\[1\].quantity: Input should be greater than 0"):
        to_order(raw)


def test_an_order_without_discount_or_shipping_has_zero_of_both(raw):
    order = to_order(raw)

    assert (order.order_discount_pct, order.shipping_net) == (Decimal(0), Decimal(0))


def test_order_discount_and_shipping_are_read_when_shown(raw):
    raw = raw.model_copy(update={"order_discount": "5%", "shipping": "EUR 12.90"})

    order = to_order(raw)

    assert (order.order_discount_pct, order.shipping_net) == (Decimal("5"), Decimal("12.90"))


def test_recorded_gemini_output_of_the_shipping_sample_passes_the_checks():
    """What Gemini returned for samples/shipping_order.png, drawn by scripts/."""
    path = Path(__file__).parent.parent / "fixtures" / "shipping_raw.json"
    order = to_order(RawOrder.model_validate_json(path.read_text(encoding="utf-8")))

    check(order)
    assert (order.order_discount_pct, order.shipping_net) == (Decimal("5"), Decimal("12.90"))


def test_an_order_discount_printed_negative_is_read(raw):
    order = to_order(raw.model_copy(update={"order_discount": "-5%"}))

    assert order.order_discount_pct == Decimal("5")
