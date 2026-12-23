import re
from collections.abc import Iterator

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from image_to_cash.errors import ManualReview
from image_to_cash.order.model import Order

READ_STEP = "Read the image"
# Values an order may leave out; None there means "not on the order".
OPTIONAL = {"payment_date", "order_discount", "shipping"}
MONEY = re.compile(r"(?:(?P<currency>[A-Z]{3}) ?)?(?P<amount>(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2})")
PERCENT = re.compile(r"(?P<number>\d+(?:\.\d+)?) ?%")


class Raw(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class RawAddress(Raw):
    name: str | None
    street: str | None
    zip: str | None
    city: str | None
    country: str | None


class RawItem(Raw):
    sku: str | None
    description: str | None
    quantity: str | None
    unit: str | None
    unit_net: str | None
    discount: str | None
    vat: str | None
    line_net: str | None


class RawOrder(Raw):
    """The order's text as Gemini copied it, None where it could not read."""

    reference: str | None
    order_date: str | None
    currency: str | None
    company: str | None
    contact_name: str | None
    alias: str | None
    email: str | None
    phone: str | None
    billing: RawAddress
    delivery: RawAddress
    payment_method: str | None
    paid_status: str | None
    payment_date: str | None
    items: list[RawItem]
    net_total: str | None = Field(description="the net total, before any order discount")
    # None when the order shows no order discount or shipping, as most do.
    order_discount: str | None = Field(None, description="a discount on the whole order")
    shipping: str | None = None
    vat_total: str | None
    gross_total: str | None


def to_order(raw: RawOrder) -> Order:
    """Turn the copied text into an Order, or stop for review if a value cannot be read."""
    # An unpaid order has no payment date; check() stops a PAID order without one.
    missing = [path for path, value in leaves(raw) if value is None and path not in OPTIONAL]
    if missing:
        raise ManualReview(READ_STEP, "unreadable: " + ", ".join(missing))

    first_name, _, last_name = raw.contact_name.partition(" ")
    try:
        data = raw.model_dump(exclude={"contact_name", "items", "order_discount", "shipping"}) | {
            "first_name": first_name,
            "last_name": last_name,
            "items": [item_data(item, raw.currency) for item in raw.items],
            "net_total": money(raw.net_total, raw.currency),
            # An order discount may be printed negative: "-5%".
            "order_discount_pct": percent(raw.order_discount.lstrip("-"))
            if raw.order_discount
            else "0",
            "shipping_net": money(raw.shipping, raw.currency) if raw.shipping else "0",
            "vat_total": money(raw.vat_total, raw.currency),
            "gross_total": money(raw.gross_total, raw.currency),
        }
        return Order.model_validate(data)
    except ValidationError as error:
        problems = [f"{field_path(e['loc'])}: {e['msg']}" for e in error.errors()]
        raise ManualReview(READ_STEP, "; ".join(problems)) from error
    except ValueError as error:
        raise ManualReview(READ_STEP, str(error)) from error


def item_data(item: RawItem, currency: str) -> dict[str, str | None]:
    """One line's fields as Item expects them: amounts and percentages without their signs."""
    return item.model_dump(exclude={"discount", "vat"}) | {
        "unit_net": money(item.unit_net, currency),
        "discount_pct": percent(item.discount),
        "vat_pct": percent(item.vat),
        "line_net": money(item.line_net, currency),
    }


def money(text: str, currency: str) -> str:
    match = MONEY.fullmatch(text)
    if not match:
        raise ValueError(f"cannot read the amount {text!r}")
    if match["currency"] not in (None, currency):
        raise ValueError(f"{text!r} is not in the order currency {currency}")
    return match["amount"].replace(",", "")


def percent(text: str) -> str:
    match = PERCENT.fullmatch(text)
    if not match:
        raise ValueError(f"cannot read the percentage {text!r}")
    return match["number"]


def leaves(model: BaseModel, prefix: str = "") -> Iterator[tuple[str, str | None]]:
    """Every text field with its path, e.g. ("items[1].sku", "CHR-ERG-01")."""
    for name, value in model:
        path = prefix + name
        if isinstance(value, BaseModel):
            yield from leaves(value, path + ".")
        elif isinstance(value, list):
            for number, item in enumerate(value, start=1):
                yield from leaves(item, f"{path}[{number}].")
        else:
            yield path, value


def field_path(loc: tuple[int | str, ...]) -> str:
    """Pydantic's ("items", 0, "quantity") as "items[1].quantity", like leaves() names it."""
    parts: list[str] = []
    for part in loc:
        if isinstance(part, int):
            parts[-1] += f"[{part + 1}]"
        else:
            parts.append(part)
    return ".".join(parts)
