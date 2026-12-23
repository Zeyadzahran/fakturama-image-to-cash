import threading
from pathlib import Path

import pytest

from image_to_cash.errors import ManualReview, StepFailed
from image_to_cash.extraction.extract import extract

FIXTURES = Path(__file__).parents[1] / "fixtures"
SAMPLE = Path(__file__).parents[2] / "samples" / "sample_order.png"
OCR = (FIXTURES / "sample_ocr.txt").read_text(encoding="utf-8").splitlines()


@pytest.fixture(autouse=True)
def recorded_ocr(monkeypatch):
    monkeypatch.setattr("image_to_cash.extraction.extract.ocr_lines", lambda image: OCR)


def test_replay_gives_the_sample_order_and_saves_both_files(order, tmp_path):
    assert extract(SAMPLE, tmp_path, replay=FIXTURES / "sample_raw.json") == order
    assert (tmp_path / "ocr.txt").read_text(encoding="utf-8").splitlines() == OCR

    # A run's own extraction.json can be replayed.
    assert extract(SAMPLE, tmp_path / "again", replay=tmp_path / "extraction.json") == order


def test_ocr_reads_the_image_while_gemini_does(monkeypatch, raw, tmp_path):
    ocr_started = threading.Event()

    def ocr(image):
        ocr_started.set()
        return OCR

    def gemini(image):
        # Sequential steps would make this wait in vain.
        assert ocr_started.wait(timeout=5)
        return raw

    monkeypatch.setattr("image_to_cash.extraction.extract.ocr_lines", ocr)
    monkeypatch.setattr("image_to_cash.extraction.extract.read_image", gemini)

    assert extract(SAMPLE, tmp_path).reference == "WEB-2026-0714-A17"


def test_bad_replay_file_fails_the_step(tmp_path):
    with pytest.raises(StepFailed, match="is not a saved extraction"):
        extract(SAMPLE, tmp_path, replay=tmp_path / "missing.json")


def test_numbers_that_do_not_add_up_stop_after_saving(raw, tmp_path):
    raw.items[1].line_net = "40.00"  # in the OCR text, but 3 x 40.00 is 120.00
    replay = tmp_path / "bad.json"
    replay.write_text(raw.model_dump_json())

    with pytest.raises(ManualReview, match="MAT-DESK-02 line net is 40.00, expected 120.00"):
        extract(SAMPLE, tmp_path / "run", replay=replay)
    assert (tmp_path / "run" / "extraction.json").exists()


def test_ocr_warnings_are_logged_and_returned(monkeypatch, raw, tmp_path, caplog):
    raw.company = "Müller Büromöbel GmbH"
    replay = tmp_path / "raw.json"
    replay.write_text(raw.model_dump_json(), encoding="utf-8")
    monkeypatch.setattr(
        "image_to_cash.extraction.extract.ocr_lines", lambda image: [*OCR, "MullerBuromobelGmbH"]
    )
    warnings = []

    order = extract(SAMPLE, tmp_path / "run", replay=replay, warnings=warnings)

    assert order.company == "Müller Büromöbel GmbH"
    assert warnings == ["company='Müller Büromöbel GmbH' is in the image text only without accents"]
    assert warnings[0] in caplog.text
