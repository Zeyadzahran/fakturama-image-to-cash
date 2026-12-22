from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from image_to_cash.errors import ManualReview

CENT = Decimal("0.01")
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Percent = Annotated[Decimal, Field(ge=0, le=100)]


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


class Record(BaseModel):
    # An empty string is as unreadable as a missing value.
    model_config = ConfigDict(str_strip_whitespace=True, str_min_length=1)


class Address(Record):
    name: str
    street: str
    zip: str
    city: str
    country: str


class Item(Record):
    sku: str
    description: str
    quantity: Annotated[Decimal, Field(gt=0)]
    unit: str
    unit_net: Money
    discount_pct: Percent
    vat_pct: Percent
    line_net: Money


class Order(Record):
    reference: str
    order_date: date
    currency: str
    company: str
    first_name: str
    last_name: str
    alias: str
    email: str
    phone: str
    billing: Address
    delivery: Address
    payment_method: str
    paid_status: str
    payment_date: date | None
    items: list[Item] = Field(min_length=1)
    net_total: Money
    vat_total: Money
    gross_total: Money

    @property
    def paid(self) -> bool:
        return self.paid_status.upper() == "PAID"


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
    if order.paid and order.payment_date is None:
        problems.append("order is PAID but has no payment date")

    if problems:
        raise ManualReview("Check the numbers", "; ".join(problems))


def match_exact(
    rows: list[dict[str, str]], wanted: dict[str, str], key: str, step: str
) -> int | None:
    """Index of the exact match for `wanted`, None if no row has its `key`.

    Stops for review on two exact matches, or on a same-`key` row with other details.
    """

    def same(row: dict[str, str], field: str) -> bool:
        return row[field].strip() == wanted[field].strip()

    exact = [i for i, row in enumerate(rows) if all(same(row, field) for field in wanted)]
    if len(exact) > 1:
        raise ManualReview(step, f"{len(exact)} exact matches for {wanted[key]}")
    if exact:
        return exact[0]
    for row in rows:
        if same(row, key):
            raise ManualReview(step, f"{wanted[key]} exists with different details: {row}")
    return None
