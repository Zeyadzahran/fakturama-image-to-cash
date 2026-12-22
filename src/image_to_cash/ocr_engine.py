"""One RapidOCR engine for the whole run: the order image and every grid header share it."""

from functools import cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rapidocr_onnxruntime import RapidOCR


@cache
def ocr_engine() -> "RapidOCR":
    """Built on first use. A new engine costs 1 s to load and its first read 2 s more than the
    next ones (measured on a grid header), and a run reads dozens of grids."""
    # Imported here: only the steps that read images need it.
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()
