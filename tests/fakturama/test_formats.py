from datetime import date
from decimal import Decimal

import pytest

from image_to_cash.errors import NumberFormat, UIFailed
from image_to_cash.fakturama.formats import (
    Vat,
    address_matches,
    currency_code,
    fakturama_date,
    fakturama_discount,
    fakturama_money,
    gross_price,
    parse_discount,
    parse_document_date,
    parse_money,
    parse_vat,
    vat_name,
)


def test_dates_look_like_the_date_field():
    assert fakturama_date(date(2026, 7, 14)) == "Jul 14, 2026"
    assert fakturama_date(date(2026, 8, 3)) == "Aug 3, 2026"


def test_an_address_tab_matches_in_both_forms(order):
    home = "Northstar Office GmbH\r\nMarta Klein\r\nFriedrichstrasse 88\r\n10117 Berlin"
    abroad = (
        "Northstar Office GmbH\r\nMarta Klein\r\nFriedrichstrasse 88\r\nDE-10117 Berlin\r\nGermany"
    )

    def matches(shown, address=order.billing):
        return address_matches(shown, "Northstar Office GmbH", "Marta Klein", address)

    assert matches(home)
    assert matches(abroad)
    assert not matches(home + "\r\nGermany")
    assert not matches(abroad.replace("Germany", "Austria"))
    assert not matches(home, order.delivery)
    assert not matches("")


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("€570.00", "570.00"),
        ("€1,234.50", "1234.50"),
        ("EUR 675", "675"),
        ("297.5", "297.5"),
        ("$500.00", "500.00"),
        ("GBP 450", "450"),
    ],
)
def test_amounts_in_every_form_fakturama_shows(text, amount):
    assert parse_money(text) == Decimal(amount)


@pytest.mark.parametrize("text", ["", "Free of shipping costs", "570,00 €"])
def test_no_amount_stops_the_run(text):
    with pytest.raises(UIFailed, match="not an amount"):
        parse_money(text)


def test_an_unknown_currency_stops_the_run():
    with pytest.raises(UIFailed, match="unknown currency 'CHF'"):
        parse_money("CHF 450")


@pytest.mark.parametrize(
    ("text", "code"),
    [("€0.00", "EUR"), ("$1,234.50", "USD"), ("£12.90", "GBP"), ("EUR 675", "EUR")],
)
def test_the_currency_of_an_amount(text, code):
    assert currency_code(text) == code


@pytest.mark.parametrize("text", ["0.00", "297.5", "CHF 450", "¥100"])
def test_an_amount_with_no_known_currency_has_no_code(text):
    with pytest.raises(UIFailed, match="currency"):
        currency_code(text)


@pytest.mark.parametrize("text", ["0,00 €", "€ 0.00", "1.234,50 EUR"])
def test_another_number_format_is_named(text):
    with pytest.raises(NumberFormat, match=f"shows amounts as '{text}', not as €1,234.50"):
        currency_code(text)


def test_a_money_field_shows_the_workspace_symbol():
    assert fakturama_money(Decimal("1234.5")) == "€1,234.50"
    assert fakturama_money(Decimal("12.9"), "GBP") == "£12.90"


def test_discounts_are_negative_fractions():
    assert parse_discount("-0.1") == Decimal("10.0")
    assert parse_discount("") == 0


def test_a_copied_vat_object():
    vat = (
        "VAT taxValue: [0.19] salesEqualizationTax: [null] code: [S] description: [VAT 19%] "
        "name: [VAT 19%] dateAdded: [Tue Dec 22 00:00:00 EET 2026] id: [2] validTo: [null]"
    )

    assert parse_vat(vat) == Vat("VAT 19%", Decimal("19.00"), "S")
    with pytest.raises(UIFailed, match="not a copied VAT"):
        parse_vat("VAT 19% (19.0%)")


def test_one_name_per_rate():
    assert vat_name(Decimal("19")) == "VAT 19%"
    assert vat_name(Decimal("19.00")) == "VAT 19%"
    assert vat_name(Decimal("7.5")) == "VAT 7.5%"


def test_gross_price_is_rounded_to_cents():
    assert gross_price(Decimal("250.00"), Decimal("19")) == Decimal("297.50")
    assert gross_price(Decimal("40.00"), Decimal("19")) == Decimal("47.60")
    assert gross_price(Decimal("0.05"), Decimal("10")) == Decimal("0.06")


def test_a_copied_amount_is_rounded_to_cents():
    assert parse_money("EUR 89.991") == Decimal("89.99")
    assert parse_money("0.16000000000000003") == Decimal("0.16")


def test_document_dates_as_java_prints_them():
    assert parse_document_date("Tue Jul 14 00:00:00 EEST 2026") == date(2026, 7, 14)
    assert parse_document_date("Tue Dec 22 00:00:00 EET 2026") == date(2026, 12, 22)
    # A zone without a name is printed as an offset.
    assert parse_document_date("Tue Jul 14 00:00:00 GMT-03:00 2026") == date(2026, 7, 14)
    with pytest.raises(UIFailed, match="not a document date"):
        parse_document_date("Jul 14, 2026")


def test_an_order_discount_shows_negative_once_typed():
    assert fakturama_discount(Decimal("0")) == "0%"
    assert fakturama_discount(Decimal("10.00")) == "-10%"
    assert fakturama_discount(Decimal("2.5")) == "-2.5%"
