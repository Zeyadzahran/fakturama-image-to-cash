import re
from pathlib import Path

from image_to_cash.errors import ManualReview
from image_to_cash.extraction.raw import RawOrder, leaves

OCR_STEP = "Check against OCR"


def ocr_lines(image: Path) -> list[str]:
    # Imported here: loading RapidOCR takes seconds, and only this step needs it.
    from rapidocr_onnxruntime import RapidOCR

    result, _ = RapidOCR()(str(image))
    return [text for _box, text, _score in result or []]


def check_ocr(raw: RawOrder, lines: list[str]) -> None:
    """Stop for review if a value Gemini read is not in the OCR text of the image."""
    # RapidOCR drops some spaces ("NorthstarOfficeGmbH"), so spaces are ignored on both sides.
    text = [line.replace(" ", "") for line in lines]
    absent = [
        f"{path}={value!r}"
        for path, value in leaves(raw)
        if value is not None and not any(in_line(value.replace(" ", ""), line) for line in text)
    ]
    if absent:
        raise ManualReview(OCR_STEP, "not in the image text: " + ", ".join(absent))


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
