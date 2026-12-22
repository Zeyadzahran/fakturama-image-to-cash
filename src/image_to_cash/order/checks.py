from decimal import ROUND_HALF_UP, Decimal

from image_to_cash.errors import ManualReview
from image_to_cash.order.model import Order

CENT = Decimal("0.01")

# The brief's mapping from the image's payment method to Fakturama's payment code.
PAYMENT_CODES = {
    "Bank Transfer": "Credit transfer",
    "Credit Card": "Credit card",
    "SEPA Direct Debit": "SEPA direct debit",
}


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def gross_price(unit_net: Decimal, vat_pct: Decimal) -> Decimal:
    return cents(unit_net * (1 + vat_pct / 100))


def check(order: Order) -> None:
    """Stop before Fakturama opens if the extracted numbers do not add up."""
    problems = []
    if order.currency.upper() != "EUR":
        problems.append(f"currency is {order.currency}, the workspace is EUR")

    for item in order.items:
        expected = cents(item.quantity * item.unit_net * (1 - item.discount_pct / 100))
        if expected != item.line_net:
            problems.append(f"{item.sku} line net is {item.line_net}, expected {expected}")

    net = sum((item.line_net for item in order.items), Decimal(0))
    if net != order.net_total:
        problems.append(f"lines add up to {net}, net total is {order.net_total}")

    net_by_rate: dict[Decimal, Decimal] = {}
    for item in order.items:
        net_by_rate[item.vat_pct] = net_by_rate.get(item.vat_pct, Decimal(0)) + item.line_net
    vat = sum((cents(rate_net * rate / 100) for rate, rate_net in net_by_rate.items()), Decimal(0))
    if vat != order.vat_total:
        problems.append(f"VAT is {order.vat_total}, expected {vat}")

    if order.net_total + order.vat_total != order.gross_total:
        problems.append(
            f"net {order.net_total} + VAT {order.vat_total} is not gross {order.gross_total}"
        )
    if order.payment_method not in PAYMENT_CODES:
        problems.append(f"payment method {order.payment_method!r} has no Fakturama payment code")
    if order.paid and order.payment_date is None:
        problems.append("order is PAID but has no payment date")

    if problems:
        raise ManualReview("Check the numbers", "; ".join(problems))
