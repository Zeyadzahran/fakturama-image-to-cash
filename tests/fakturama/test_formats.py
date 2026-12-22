from datetime import date

from image_to_cash.fakturama.formats import fakturama_date


def test_dates_look_like_the_date_field():
    assert fakturama_date(date(2026, 7, 14)) == "Jul 14, 2026"
    assert fakturama_date(date(2026, 8, 3)) == "Aug 3, 2026"
