from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Percent = Annotated[Decimal, Field(ge=0, le=100)]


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
    net_total: Money  # the lines' sum, before the order discount and shipping
    # Order-level values; most orders, the brief's sample included, have neither.
    order_discount_pct: Percent = Decimal(0)
    shipping_net: Money = Decimal(0)
    vat_total: Money
    gross_total: Money

    @property
    def paid(self) -> bool:
        return self.paid_status.upper() == "PAID"
