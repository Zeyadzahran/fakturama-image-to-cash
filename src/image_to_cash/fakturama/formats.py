"""How Fakturama shows values as text. No pywinauto here, so the flow can use it offline."""

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from image_to_cash.errors import UIFailed
from image_to_cash.order.model import Address

# The tab titles of Order and Invoice editors until their first Save.
NEW_ORDER = "New Order"
NEW_INVOICE = "New Invoice"

# The address tabs of a Debtor editor, and the roles in its address type popup.
MAIN_ADDRESS = "Main address"
SECOND_ADDRESS = "additional address #1"
ROLES = ("Invoice addr.", "Delivery addr.")
# The VAT code the brief asks for, as a copied VAT holds it and as the VAT editor shows it.
STANDARD_CODE = "S"
STANDARD_RATE = f"{STANDARD_CODE} (Standard rate)"


def fakturama_date(day: date) -> str:
    """A date as the Date field shows it: Jul 14, 2026."""
    return f"{day:%b} {day.day}, {day.year}"


def parse_document_date(text: str) -> date:
    """A Documents row's date, copied as Java prints it: Tue Jul 14 00:00:00 EEST 2026."""
    match = re.fullmatch(r"\w{3} (\w{3} \d{1,2}) [\d:]{8} \w+ (\d{4})", text)
    if not match:
        raise UIFailed(f"not a document date: {text!r}")
    return datetime.strptime(f"{match[1]} {match[2]}", "%b %d %Y").date()


def address_matches(shown: str, company: str, person: str, address: Address) -> bool:
    """Whether an Order's address tab shows this address.

    The tab shows company, person, street, and ZIP with city, one per line; an additional name
    is not shown. For a country other than the workspace's own, Fakturama puts the country code
    before the ZIP (DE-10117 Berlin) and adds the country as a last line.
    """
    lines = [line.strip() for line in shown.splitlines() if line.strip()]
    start = [company, person, address.street]
    zip_city = f"{address.zip} {address.city}"
    if lines == [*start, zip_city]:
        return True
    return (
        len(lines) == 5
        and lines[:3] == start
        and re.fullmatch(rf"[A-Z]{{2}}-{re.escape(zip_city)}", lines[3]) is not None
        and lines[4] == address.country
    )


CENT = Decimal("0.01")


def parse_money(text: str) -> Decimal:
    """An amount as Fakturama shows it: €1,234.50 in a field, EUR 675 in a copied cell, 297.5 in
    a copied product price. Another currency stops the run, because the brief's order is in EUR.

    Rounded to cents as the documents show it: a copied line total can hold more digits
    (3 x 33.33 less 10 % is 89.991).
    """
    match = re.fullmatch(r"(?:€|EUR )?(-?[\d,]+(?:\.\d+)?)", text.strip())
    if not match:
        raise UIFailed(f"not an amount in EUR: {text!r}")
    return Decimal(match[1].replace(",", "")).quantize(CENT, ROUND_HALF_UP)


def fakturama_money(amount: Decimal) -> str:
    """An amount as a money field shows it: €1,234.50."""
    return f"€{amount:,.2f}"


def fakturama_discount(pct: Decimal) -> str:
    """An order discount as its field shows it: 0%, or -10% after typing 10 (probe)."""
    return f"-{pct.normalize():f}%" if pct else "0%"


def parse_discount(text: str) -> Decimal:
    """A copied Items discount as a percentage: -0.1 is 10 %, empty is 0."""
    try:
        return -Decimal(text or "0") * 100
    except InvalidOperation:
        raise UIFailed(f"not a discount: {text!r}") from None


@dataclass(frozen=True)
class Vat:
    name: str
    rate: Decimal  # in percent, e.g. 19
    code: str


def parse_vat(text: str) -> Vat:
    """A VAT as a copied cell holds it: Fakturama copies the whole object, e.g.
    VAT taxValue: [0.19] ... code: [S] description: [VAT 19%] name: [VAT 19%] ...
    """
    fields = dict(re.findall(r"(\w+): \[([^\]]*)\]", text))
    if not text.startswith("VAT ") or not {"taxValue", "code", "name"} <= fields.keys():
        raise UIFailed(f"not a copied VAT: {text[:80]!r}")
    return Vat(fields["name"], Decimal(fields["taxValue"]) * 100, fields["code"])


def vat_name(rate: Decimal) -> str:
    """The name the bot gives a VAT rate: VAT 19%, never VAT 19.0%, so a rate has one name."""
    return f"VAT {rate.normalize():f}%"


def gross_price(net: Decimal, rate: Decimal) -> Decimal:
    """A product's master price: Fakturama's product editor takes the gross (brief rule)."""
    return (net * (1 + rate / 100)).quantize(CENT, ROUND_HALF_UP)
