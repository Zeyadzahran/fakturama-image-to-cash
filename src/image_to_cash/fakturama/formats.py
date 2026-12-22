"""How Fakturama shows values as text. No pywinauto here, so the flow can use it offline."""

import re
from datetime import date

from image_to_cash.order.model import Address

# The address tabs of a Debtor editor, and the roles in its address type popup.
MAIN_ADDRESS = "Main address"
SECOND_ADDRESS = "additional address #1"
ROLES = ("Invoice addr.", "Delivery addr.")


def fakturama_date(day: date) -> str:
    """A date as the Date field shows it: Jul 14, 2026."""
    return f"{day:%b} {day.day}, {day.year}"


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
