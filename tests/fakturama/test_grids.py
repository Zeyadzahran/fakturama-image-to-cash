import pytest

from image_to_cash.errors import UIFailed
from image_to_cash.fakturama.grids import ADDRESSES, DOCUMENTS, ITEMS, parse_row

# Rows copied from Fakturama 2.2.1 with EUR on 2026-12-22 (the address row on 2026-12-21).
DOCUMENT_ROW = (
    "ICON_ORDER\tPO000001\tTue Jul 14 00:00:00 EEST 2026\tNorthstar Office GmbH, Marta Klein"
    "\tWEB-2026-0714-A17\tCOMMAND_ORDER_PENDING\t450.0\tnull"
)
ADDRESS_ROW = (
    "CUST000001\tMarta\tKlein\tNorthstar Office GmbH\t10117\tBerlin\tBILLING,DELIVERY\tnull\tnull"
)
VAT = (
    "VAT taxValue: [0.0] salesEqualizationTax: [null] code: [E] description: [Free of Tax] "
    "name: [Tax-free] dateAdded: [Mon Dec 21 00:00:00 EET 2026] modifiedBy: [Zeyad] "
    "modified: [null] id: [1] deleted: [false] validFrom: [Mon Dec 21 00:00:00 EET 2026] "
    "validTo: [null]"
)
ITEM_ROW = f"2.00\tCHR-ERG-01\tnull\tErgonomic Desk Chair\t\t{VAT}\tEUR 250\t-0.1\tEUR 450"


def test_document_row():
    row = parse_row(DOCUMENT_ROW, DOCUMENTS)

    assert row["Document"] == "PO000001"
    assert row["Cust.Ref."] == "WEB-2026-0714-A17"
    assert row["Total"] == "450.0"
    assert row["Printed"] == ""


def test_address_row_keeps_the_full_company_cut_off_on_screen():
    row = parse_row(ADDRESS_ROW, ADDRESSES)

    assert row["Company"] == "Northstar Office GmbH"
    assert (row["ZIP"], row["City"]) == ("10117", "Berlin")


def test_item_row_keeps_the_vat_object_and_empty_cells():
    row = parse_row(ITEM_ROW + "\r\n", ITEMS)

    assert row["Item No."] == "CHR-ERG-01"
    assert row["Picture"] == row["Description"] == ""
    assert "code: [E]" in row["VAT"]
    assert (row["U.Price"], row["Discount"], row["Price"]) == ("EUR 250", "-0.1", "EUR 450")


def test_a_changed_copy_format_stops_the_run():
    with pytest.raises(UIFailed, match="expected 9 cells, copied 8"):
        parse_row(DOCUMENT_ROW, ITEMS)
