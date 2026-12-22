from image_to_cash.errors import UIFailed

# Cells of one copied row, in copy order. Fakturama copies every cell, also those cut off on
# screen, as tab-separated text; empty cells come as "null".
DOCUMENTS = ("Icon", "Document", "Date", "Name", "Cust.Ref.", "State", "Total", "Printed")
# The last two columns are off screen in the selector and were null in every copy.
ADDRESSES = ("No.", "First Name", "Name", "Company", "ZIP", "City", "Roles", "Extra 1", "Extra 2")
# Pos. is a row header and is not copied.
ITEMS = (
    "Qty.",
    "Item No.",
    "Picture",
    "Name",
    "Description",
    "VAT",
    "U.Price",
    "Discount",
    "Price",
)


def parse_row(text: str, columns: tuple[str, ...]) -> dict[str, str]:
    """One copied row as {column: value}; a different number of cells stops the run."""
    cells = text.rstrip("\r\n").split("\t")
    if len(cells) != len(columns):
        # A changed copy format must stop the run, not shift every value one column.
        raise UIFailed(f"expected {len(columns)} cells, copied {len(cells)}: {text!r}")
    return {
        column: "" if cell == "null" else cell for column, cell in zip(columns, cells, strict=True)
    }
