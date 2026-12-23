from pathlib import Path

import pytest

from image_to_cash.errors import ManualReview
from image_to_cash.extraction.ocr import check_ocr

FIXTURES = Path(__file__).parents[1] / "fixtures"
OCR = (FIXTURES / "sample_ocr.txt").read_text(encoding="utf-8").splitlines()


def test_recorded_values_are_all_in_the_recorded_ocr_text(raw):
    # The OCR text has "+493055501420" and "NorthstarOfficeGmbH" without spaces.
    check_ocr(raw, OCR)


def test_value_missing_from_the_image_text_stops(raw):
    raw.items[0].sku = "CHR-ERG-0I"
    raw.net_total = "EUR 575.00"

    with pytest.raises(ManualReview, match="items\\[1\\].sku='CHR-ERG-0I', net_total='EUR 575.00'"):
        check_ocr(raw, OCR)


@pytest.mark.parametrize(
    ("field", "value"),
    [("sku", "CHR-ERG-0"), ("unit_net", "50.00"), ("vat", "9%")],
)
def test_value_cut_short_at_either_end_stops(raw, field, value):
    setattr(raw.items[0], field, value)

    with pytest.raises(ManualReview, match=f"items\\[1\\].{field}"):
        check_ocr(raw, OCR)


def test_street_missing_its_last_digit_stops(raw):
    raw.billing.street = "Friedrichstrasse 8"

    with pytest.raises(ManualReview, match="billing.street"):
        check_ocr(raw, OCR)


def test_paid_is_not_found_inside_unpaid(raw):
    lines = [line.replace("PAID", "UNPAID") for line in OCR]

    with pytest.raises(ManualReview, match="paid_status='PAID'"):
        check_ocr(raw, lines)


def test_absent_payment_date_is_not_checked(raw):
    raw.payment_date = None

    check_ocr(raw, OCR)


def test_exact_match_gives_no_warning(raw):
    assert check_ocr(raw, OCR) == []


@pytest.mark.parametrize(
    ("value", "ocr_line"),
    [
        ("Müller Büromöbel GmbH", "MullerBuromobelGmbH"),
        ("Königstraße 12", "KonigstraBe 12"),
        ("Königstraße 12", "Konigstrasse 12"),
        ("München", "80331 Munchen"),
        ("Café René", "Cafe Rene"),
    ],
)
def test_value_the_ocr_reads_without_accents_passes_with_a_warning(raw, value, ocr_line):
    raw.billing.street = value

    warnings = check_ocr(raw, [*OCR, ocr_line])

    assert warnings == [f"billing.street={value!r} is in the image text only without accents"]
    assert raw.billing.street == value


def test_value_that_differs_beyond_accents_still_stops(raw):
    raw.company = "Müller Büromöbel GmbH"

    with pytest.raises(ManualReview, match="company='Müller Büromöbel GmbH'"):
        check_ocr(raw, [*OCR, "MullerBurobedarfGmbH"])
