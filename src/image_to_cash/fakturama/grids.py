from collections import Counter
from dataclasses import dataclass

import numpy as np
from PIL import Image

from image_to_cash.errors import UIFailed
from image_to_cash.ocr_engine import ocr_engine

# Cells of one copied row, in copy order. Fakturama copies every cell, also those cut off on
# screen, as tab-separated text; empty cells come as "null".
DOCUMENTS = ("Icon", "Document", "Date", "Name", "Cust.Ref.", "State", "Total", "Printed")
# The last two columns are off screen in the selector and were null in every copy.
ADDRESSES = ("No.", "First Name", "Name", "Company", "ZIP", "City", "Roles", "Extra 1", "Extra 2")
# The Products list and the product selector. VAT is copied as the whole VAT object.
PRODUCTS = ("Item No.", "Name", "Description", "Stock", "Price", "VAT")
# Standard is true or false; Value is a fraction (0.19). The VAT code is not in the list.
VATS = ("Standard", "Name", "Description", "Value")
# The terms of payment list.
PAYMENTS = ("Standard", "Name", "Description", "Discount", "Disc. Days", "Net Days")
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
    """One copied row as {column: value}."""
    cells = text.rstrip("\r\n").split("\t")
    if len(cells) != len(columns):
        # A changed copy format must stop the run, not shift every value one column.
        raise UIFailed(f"expected {len(columns)} cells, copied {len(cells)}: {text!r}")
    return {
        column: "" if cell == "null" else cell for column, cell in zip(columns, cells, strict=True)
    }


@dataclass(frozen=True)
class Word:
    """A word OCR found, in pixels of the grid's screenshot."""

    text: str
    left: int
    top: int
    right: int
    bottom: int


@dataclass(frozen=True)
class Grid:
    """A grid pane as one screenshot showed it: where its columns and rows are on screen.

    UIA sees the grid as one pane with no rows or cells, so the header row is read with OCR.
    """

    left: int
    top: int
    image: Image.Image
    header: list[Word]
    row_height: int

    @classmethod
    def from_image(cls, left: int, top: int, image: Image.Image) -> "Grid":
        """The grid in a screenshot of its pane, taken at (left, top) on screen."""
        header = header_words(ocr_words(image.crop((0, 0, image.width, HEADER_BAND))))
        if not header:
            raise UIFailed("no header row found in the grid")
        # Rows are as tall as the header row.
        return cls(left, top, image, header, header_height(image, header))

    def column(self, name: str) -> tuple[int, int]:
        """The column's x range in the screenshot: from its header to the next header."""
        words = sorted(self.header, key=lambda word: word.left)
        found = [i for i, word in enumerate(words) if word.text == name]
        if len(found) != 1:
            raise UIFailed(f"column {name!r} not found in the header {[w.text for w in words]}")
        i = found[0]
        end = words[i + 1].left if i + 1 < len(words) else words[i].right
        return words[i].left, end

    def point(self, row: int, column: str) -> tuple[int, int]:
        """A screen point inside the cell: row 0 is the first row under the header."""
        if self.row_height * (row + 2) > self.image.height:
            raise UIFailed(f"row {row + 1} is not visible in the grid")
        start, end = self.column(column)
        y = self.row_height * (row + 1) + self.row_height // 2
        return self.left + (start + end) // 2, self.top + y

    def is_empty(self, row: int = 0) -> bool:
        """True if the row shows only background; decided from the picture, never by copying.

        Only the part under the header words counts: columns have fixed widths, so on a wide
        window the blank space beside them would push a filled row under EMPTY_INK.
        """
        top = self.row_height * (row + 1)
        left = min(word.left for word in self.header)
        right = max(word.right for word in self.header)
        band = self.image.crop((left, top + 3, right, top + self.row_height - 3))
        return ink(band) < EMPTY_INK


# Tall enough for the header row at 100-150 % display scale; rows below it are ignored.
HEADER_BAND = 60
# Share of pixels far from the background, under the header words. Measured on the test
# pictures: empty rows 0.6-0.7 % (column lines), rows with text 5.8 % or more.
EMPTY_INK = 0.02


def ocr_words(image: Image.Image) -> list[Word]:
    result, _ = ocr_engine()(np.array(image.convert("RGB")))
    return [
        Word(text, int(box[0][0]), int(box[0][1]), int(box[2][0]), int(box[2][1]))
        for box, text, _score in result or []
    ]


# Every header the bot reads. A header word OCR missed would widen the column before it, and a
# click meant for one cell would land in the next one, so each header must be read whole.
HEADERS = (
    ("Document", "Date", "Name", "Cust.Ref.", "State", "Total", "Printed"),
    ("No.", "First Name", "Name", "Company", "ZIP", "City"),
    PRODUCTS,
    VATS,
    PAYMENTS,
    (
        "Pos.",
        "Qty.",
        "Item No.",
        "Picture",
        "Name",
        "Description",
        "VAT",
        "U.Price",
        "Discount",
        "Price",
    ),
)


def header_words(words: list[Word]) -> list[Word]:
    """The words on the topmost line: the header row, not the first data row under it."""
    if not words:
        raise UIFailed("no header row found in the grid")
    first = min(words, key=lambda word: word.top)
    line = [word for word in words if first.top <= (word.top + word.bottom) / 2 <= first.bottom]
    texts = {word.text for word in line}
    if not any(set(header) <= texts for header in HEADERS):
        raise UIFailed(f"unknown or partly read grid header: {sorted(texts)}")
    return line


def header_height(image: Image.Image, header: list[Word]) -> int:
    """Where the first row starts: the most common answer beside each header word.

    One column alone can be fooled, for example by the dotted focus border of a selected row.
    """
    return Counter(header_bottom(image, word) for word in header).most_common(1)[0][0]


def header_bottom(image: Image.Image, word: Word) -> int:
    x = min(word.right + 4, image.width - 1)
    y = (word.top + word.bottom) // 2
    background = image.getpixel((x, y))
    while y + 1 < image.height and close(image.getpixel((x, y + 1)), background):
        y += 1
    y += 1
    if y + 1 >= image.height:
        raise UIFailed("the grid's picture shows no row under the header")
    # The header's bottom line has the header colour when the grid has focus, another one when
    # not. A one-pixel band of its own, even sideways, is that line. The dotted focus border of
    # a selected row is not even sideways.
    pixel = image.getpixel((x, y))
    below = image.getpixel((x, min(y + 1, image.height - 1)))
    beside = image.getpixel((min(x + 1, image.width - 1), y))
    if not close(pixel, below) and close(pixel, beside):
        y += 1
    return y


def close(a: tuple, b: tuple) -> bool:
    return sum(abs(int(i) - int(j)) for i, j in zip(a[:3], b[:3], strict=True)) < 30


def ink(image: Image.Image) -> float:
    """Share of pixels far from the most common colour."""
    pixels = np.array(image.convert("RGB")).reshape(-1, 3).astype(int)
    colours, counts = np.unique(pixels, axis=0, return_counts=True)
    background = colours[counts.argmax()]
    return float((np.abs(pixels - background).sum(axis=1) > 100).mean())
