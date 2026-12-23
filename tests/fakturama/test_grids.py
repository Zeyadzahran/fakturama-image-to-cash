from pathlib import Path

import pytest
from PIL import Image

from image_to_cash.errors import UIFailed
from image_to_cash.fakturama.grids import (
    ADDRESSES,
    DOCUMENTS,
    ITEMS,
    PRODUCTS,
    VATS,
    Grid,
    Word,
    header_height,
    header_words,
    parse_row,
)

GRIDS = Path(__file__).parents[1] / "fixtures" / "grids"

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
# Rows of the Products and VATs lists, copied on 2026-12-22.
VAT_19 = (
    "VAT taxValue: [0.19] salesEqualizationTax: [null] code: [S] description: [VAT 19%] "
    "name: [VAT 19%] dateAdded: [Tue Dec 22 00:00:00 EET 2026] modifiedBy: [Zeyad] "
    "modified: [null] id: [2] deleted: [false] validFrom: [Tue Dec 22 00:00:00 EET 2026] "
    "validTo: [null]"
)
PRODUCT_ROW = f"FO-A\tField order A\tnull\tnull\t297.5\t{VAT_19}"
VAT_ROW = "false\tVAT 19%\tVAT 19%\t0.19"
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


def test_product_and_vat_rows():
    product = parse_row(PRODUCT_ROW, PRODUCTS)
    vat = parse_row(VAT_ROW, VATS)

    assert (product["Item No."], product["Description"], product["Price"]) == ("FO-A", "", "297.5")
    assert "code: [S]" in product["VAT"]
    assert (vat["Name"], vat["Value"]) == ("VAT 19%", "0.19")


def test_a_changed_copy_format_stops_the_run():
    with pytest.raises(UIFailed, match="expected 9 cells, copied 8"):
        parse_row(DOCUMENT_ROW, ITEMS)


# RapidOCR on the top of tests/fixtures/grids/items.png: the header, then the first row.
ITEMS_OCR = [
    Word("Pos.", 4, 4, 32, 22),
    Word("Qty.", 55, 4, 82, 23),
    Word("Item No.", 180, 5, 239, 20),
    Word("Picture", 304, 4, 353, 22),
    Word("Name", 430, 5, 473, 21),
    Word("Description", 555, 5, 633, 22),
    Word("VAT", 679, 4, 708, 21),
    Word("U.Price", 805, 3, 853, 21),
    Word("Discount", 930, 5, 991, 21),
    Word("Price", 1054, 4, 1090, 22),
    Word("2.00CHR-FRG-01", 141, 30, 264, 44),
    Word("Fraonomic Des.", 431, 30, 535, 44),
]
# The same for documents.png: Documents > Orders with eight rows, then empty rows.
DOCUMENTS_OCR = [
    Word("Document", 173, 5, 245, 20),
    Word("Date", 341, 4, 376, 22),
    Word("Name", 509, 4, 552, 22),
    Word("Cust.Ref.", 677, 5, 736, 20),
    Word("State", 843, 4, 881, 22),
    Word("Total", 1010, 4, 1047, 21),
    Word("Printed", 1177, 4, 1228, 22),
    Word("PO000001", 177, 30, 244, 45),
]


# documents-focused.png is the same grid with focus: a darker header and row 1 selected (blue).
FOCUSED_OCR = [
    Word("Document", 174, 5, 245, 21),
    Word("Date", 341, 4, 375, 23),
    Word("Name", 509, 4, 552, 23),
    Word("Cust.Ref.", 677, 5, 735, 21),
    Word("State", 843, 3, 881, 23),
    Word("Total", 1011, 4, 1045, 23),
    Word("Printed", 1178, 5, 1228, 21),
]


def grid(name, words, left=1000, top=500):
    image = Image.open(GRIDS / name).convert("RGB")
    header = header_words(words)
    return Grid(left, top, image, header, header_height(image, header))


def test_header_words_leave_out_the_first_row():
    assert [word.text for word in header_words(ITEMS_OCR)][-1] == "Price"
    assert "PO000001" not in [word.text for word in header_words(DOCUMENTS_OCR)]


def test_rows_start_under_the_header_line_with_or_without_focus():
    # Measured on the pictures: the header and each row are 25 px, line included.
    assert grid("items.png", ITEMS_OCR).row_height == 25
    assert grid("documents.png", DOCUMENTS_OCR).row_height == 25
    assert grid("documents-focused.png", FOCUSED_OCR).row_height == 25


def test_point_is_inside_the_cell_on_screen():
    items = grid("items.png", ITEMS_OCR)
    x, y = items.point(0, "Qty.")

    assert 1055 < x < 1180  # Qty. runs from its header to Item No.
    assert 500 + items.row_height < y < 500 + 2 * items.row_height


def test_a_header_word_ocr_missed_stops_the_run():
    # Without "Item No.", Qty. would reach to Picture and a Qty. click would land in Item No.
    words = [word for word in ITEMS_OCR if word.text != "Item No."]

    with pytest.raises(UIFailed, match="partly read grid header"):
        header_words(words)


def test_a_row_the_grid_does_not_show_stops_the_run():
    items = grid("items.png", ITEMS_OCR)  # 52 px: the header and one row

    with pytest.raises(UIFailed, match="row 2 is not visible"):
        items.point(1, "Qty.")


def test_a_column_missing_from_the_header_stops_the_run():
    with pytest.raises(UIFailed, match="column 'Total' not found"):
        grid("items.png", ITEMS_OCR).column("Total")


def test_empty_rows_are_told_from_the_picture():
    documents = grid("documents.png", DOCUMENTS_OCR)

    assert not documents.is_empty(0)
    assert not documents.is_empty(7)  # PO000008
    assert documents.is_empty(8)
    assert not grid("items.png", ITEMS_OCR).is_empty(0)
    focused = grid("documents-focused.png", FOCUSED_OCR)
    assert not focused.is_empty(0)  # selected: white text on blue
    assert focused.is_empty(8)


# vats.png is the VAT list from docs/runs/clean/05-vat.png: Tax-free, then VAT 19% selected.
VATS_OCR = [
    Word("Standard", 5, 6, 67, 21),
    Word("Name", 129, 5, 172, 21),
    Word("Description", 255, 4, 334, 23),
    Word("Value", 380, 3, 418, 22),
    Word("Tax-free", 130, 28, 186, 47),
]


def test_a_wide_window_does_not_hide_a_filled_row():
    image = Image.open(GRIDS / "vats.png").convert("RGB")
    # Columns keep their widths, so a wider window only adds blank row lines on the right.
    wide = Image.new("RGB", (3000, image.height))
    wide.paste(image.crop((image.width - 1, 0, image.width, image.height)).resize(wide.size))
    wide.paste(image, (0, 0))
    header = header_words(VATS_OCR)
    vats = Grid(0, 0, wide, header, header_height(wide, header))

    assert not vats.is_empty(0)
    assert not vats.is_empty(1)
    assert vats.is_empty(2)
