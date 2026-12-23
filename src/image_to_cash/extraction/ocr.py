import re
import unicodedata
from pathlib import Path

from image_to_cash.errors import ManualReview
from image_to_cash.extraction.raw import RawOrder, leaves
from image_to_cash.ocr_engine import ocr_engine

OCR_STEP = "Check against OCR"


def ocr_lines(image: Path) -> list[str]:
    result, _ = ocr_engine()(str(image))
    return [text for _box, text, _score in result or []]


def check_ocr(raw: RawOrder, lines: list[str]) -> list[str]:
    """Stop for review if a value Gemini read is not in the OCR text of the image.

    Returns a warning for each value found only once accents are dropped: RapidOCR reads
    "Müller" as "Muller" and "Königstraße" as "KonigstraBe". Gemini's spelling is kept.
    """
    # RapidOCR drops some spaces ("NorthstarOfficeGmbH"), so spaces are ignored on both sides.
    text = [line.replace(" ", "") for line in lines]
    folded_text = [fold(line, "ss") for line in text]
    absent, warnings = [], []
    for path, value in leaves(raw):
        if value is None:
            continue
        value_text = value.replace(" ", "")
        if any(in_line(value_text, line) for line in text):
            continue
        forms = {fold(value_text, "ss"), fold(value_text, "B")}
        if any(in_line(form, line) for form in forms for line in folded_text):
            warnings.append(f"{path}={value!r} is in the image text only without accents")
        else:
            absent.append(f"{path}={value!r}")
    if absent:
        raise ManualReview(OCR_STEP, "not in the image text: " + ", ".join(absent))
    return warnings


def fold(text: str, sharp_s: str) -> str:
    """text without accents, and with ß written as sharp_s ("ss", or "B" as RapidOCR reads it)."""
    plain = unicodedata.normalize("NFKD", text.replace("ß", sharp_s))
    return "".join(char for char in plain if not unicodedata.combining(char))


def in_line(value: str, line: str) -> bool:
    """True if value is in line without cutting a number or a word: "8" is not in "88".

    A digit may touch a letter, because OCR joins "10117" and "Berlin" into "10117Berlin".
    """
    pattern = re.escape(value)
    if value[:1].isalnum():
        pattern = rf"(?<!{same_kind(value[0])}){pattern}"
    if value[-1:].isalnum():
        pattern = rf"{pattern}(?!{same_kind(value[-1])})"
    return re.search(pattern, line) is not None


def same_kind(char: str) -> str:
    return r"\d" if char.isdigit() else r"[^\W\d_]"
