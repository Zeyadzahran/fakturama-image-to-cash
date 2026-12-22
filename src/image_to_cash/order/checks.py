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

    # As Fakturama computes it (probe): the order discount comes off the lines' net, and
    # shipping is added net and taxed at the lines' rate.
    keep = 1 - order.order_discount_pct / 100
    taxed: dict[Decimal, Decimal] = {}
    for item in order.items:
        taxed[item.vat_pct] = taxed.get(item.vat_pct, Decimal(0)) + item.line_net * keep
    if order.shipping_net and len(taxed) > 1:
        problems.append("shipping on an order with several VAT rates: its VAT rate is unclear")
    taxed[next(iter(taxed))] += order.shipping_net
    vat = sum((cents(net * rate / 100) for rate, net in taxed.items()), Decimal(0))
    if vat != order.vat_total:
        problems.append(f"VAT is {order.vat_total}, expected {vat}")

    gross = cents(order.net_total * keep) + order.shipping_net + order.vat_total
    if gross != order.gross_total:
        problems.append(f"net, discount, shipping and VAT make {gross}, not {order.gross_total}")
    if order.payment_method not in PAYMENT_CODES:
        problems.append(f"payment method {order.payment_method!r} has no Fakturama payment code")
    if order.paid and order.payment_date is None:
        problems.append("order is PAID but has no payment date")

    if problems:
        raise ManualReview("Check the numbers", "; ".join(problems))
