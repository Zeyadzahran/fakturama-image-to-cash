import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import ValidationError

from image_to_cash.errors import StepFailed
from image_to_cash.extraction.gemini import read_image
from image_to_cash.extraction.ocr import check_ocr, ocr_lines
from image_to_cash.extraction.raw import READ_STEP, RawOrder, to_order
from image_to_cash.order.checks import check
from image_to_cash.order.model import Order

log = logging.getLogger("image_to_cash")


def extract(
    image: Path, out_dir: Path, replay: Path | None = None, warnings: list[str] | None = None
) -> Order:
    """Read the image into a checked Order, saving what was read in out_dir.

    With `replay`, Gemini's saved answer is used instead of a new call; OCR still runs.
    Differences that do not stop the run are logged and added to `warnings`.
    """
    with ThreadPoolExecutor(max_workers=1) as pool:
        # OCR reads the image while Gemini does: neither needs the other. On the sample, OCR
        # takes about 15 s and Gemini about 9 s.
        ocr = pool.submit(ocr_lines, image)
        if replay:
            try:
                raw = RawOrder.model_validate_json(replay.read_text(encoding="utf-8"))
            except (OSError, ValidationError) as error:
                raise StepFailed(
                    READ_STEP, f"{replay} is not a saved extraction: {error}"
                ) from error
        else:
            raw = read_image(image)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "extraction.json").write_text(raw.model_dump_json(indent=2), encoding="utf-8")
        lines = ocr.result()

    # OCR is checked before the arithmetic so a misread number is reported by name.
    (out_dir / "ocr.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for warning in check_ocr(raw, lines):
        log.warning(warning)
        if warnings is not None:
            warnings.append(warning)

    order = to_order(raw)
    check(order)
    return order
