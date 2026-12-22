from decimal import Decimal

import pytest

from image_to_cash.errors import ManualReview
from image_to_cash.order.checks import check, gross_price
from image_to_cash.order.model import Item


def test_sample_order_passes_every_check(order):
    check(order)


def test_line_that_needs_rounding_passes(order):
    order.items = [
        Item(
            sku="PEN-01",
            description="Pen",
            quantity=Decimal("3"),
            unit="pcs",
            unit_net=Decimal("33.33"),
            discount_pct=Decimal("15"),
            vat_pct=Decimal("19"),
            line_net=Decimal("84.99"),
        )
    ]
    order.net_total, order.vat_total, order.gross_total = (
        Decimal("84.99"),
        Decimal("16.15"),
        Decimal("101.14"),
    )

    check(order)


def test_vat_is_computed_per_rate(order):
    order.items[1].vat_pct = Decimal("7")
    order.vat_total = Decimal("85.50") + Decimal("8.40")
    order.gross_total = order.net_total + order.vat_total

    check(order)


def test_wrong_line_net_stops_for_review(order):
    order.items[0].line_net = Decimal("500.00")

    with pytest.raises(ManualReview, match="CHR-ERG-01 line net is 500.00, expected 450.00"):
        check(order)


def test_vat_and_gross_wrong_by_the_same_amount_still_stops(order):
    order.vat_total += 10
    order.gross_total += 10

    with pytest.raises(ManualReview, match="VAT is 118.30, expected 108.30"):
        check(order)


def test_gross_that_is_not_net_plus_vat_stops(order):
    order.gross_total = Decimal("679.30")

    with pytest.raises(ManualReview, match="is not gross 679.30"):
        check(order)


def test_other_currency_stops(order):
    order.currency = "USD"

    with pytest.raises(ManualReview, match="currency is USD"):
        check(order)


def test_unmapped_payment_method_stops(order):
    order.payment_method = "Cheque"

    with pytest.raises(ManualReview, match="'Cheque' has no Fakturama payment code"):
        check(order)


def test_every_problem_is_reported_at_once(order):
    order.net_total = Decimal("575.00")
    order.payment_date = None

    with pytest.raises(ManualReview) as stop:
        check(order)
    assert "net total is 575.00" in stop.value.reason
    assert "no payment date" in stop.value.reason


def test_unpaid_order_needs_no_payment_date(order):
    order.paid_status = "UNPAID"
    order.payment_date = None

    check(order)


@pytest.mark.parametrize(
    ("unit_net", "vat_pct", "gross"),
    [("250.00", "19", "297.50"), ("40.00", "19", "47.60"), ("0.50", "5", "0.53")],
)
def test_gross_price_rounds_half_up_to_cents(unit_net, vat_pct, gross):
    assert gross_price(Decimal(unit_net), Decimal(vat_pct)) == Decimal(gross)
