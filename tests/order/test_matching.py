import pytest

from image_to_cash.errors import ManualReview
from image_to_cash.order.matching import match_exact

NORTHSTAR = {
    "Company": "Northstar Office GmbH",
    "First Name": "Marta",
    "Name": "Klein",
    "ZIP": "10117",
    "City": "Berlin",
}
OTHER = NORTHSTAR | {"Company": "Acme AG"}


def match(rows):
    return match_exact(rows, NORTHSTAR, key=("Company", "First Name", "Name"), step="Debtor")


def test_one_exact_row_is_selected():
    assert match([OTHER, NORTHSTAR | {"Company": " Northstar Office GmbH "}]) == 1


def test_exact_row_wins_over_another_branch_of_the_same_company():
    assert match([NORTHSTAR | {"ZIP": "10119"}, NORTHSTAR]) == 1


def test_no_row_with_the_key_means_create():
    assert match([OTHER]) is None
    assert match([]) is None


def test_another_person_at_the_same_company_is_a_new_customer():
    assert match([NORTHSTAR | {"First Name": "Jonas"}]) is None


def test_two_exact_rows_stop_for_review():
    with pytest.raises(ManualReview, match="2 exact matches for Northstar Office GmbH Marta"):
        match([NORTHSTAR, NORTHSTAR])


def test_same_person_with_another_zip_stops_for_review():
    with pytest.raises(ManualReview, match="exists with different details"):
        match([NORTHSTAR | {"ZIP": "10119"}])


def test_missing_column_fails_loudly():
    with pytest.raises(KeyError):
        match([{"Company": "Northstar Office GmbH", "City": "Berlin"}])
