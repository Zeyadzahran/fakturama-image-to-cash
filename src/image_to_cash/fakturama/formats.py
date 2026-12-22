"""How Fakturama shows values as text. No pywinauto here, so the flow can use it offline."""

from datetime import date


def fakturama_date(day: date) -> str:
    """A date as the Date field shows it: Jul 14, 2026."""
    return f"{day:%b} {day.day}, {day.year}"
