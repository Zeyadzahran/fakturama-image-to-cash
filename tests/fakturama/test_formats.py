from datetime import date

from image_to_cash.fakturama.formats import address_matches, fakturama_date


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
