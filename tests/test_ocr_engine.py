import sys
from types import ModuleType

from PIL import Image

from image_to_cash.extraction.ocr import ocr_lines
from image_to_cash.fakturama.grids import ocr_words
from image_to_cash.ocr_engine import ocr_engine


def test_the_order_image_and_every_grid_share_one_engine(monkeypatch, tmp_path):
    built = []

    class RapidOCR:
        def __init__(self):
            built.append(self)

        def __call__(self, image):
            return [([[0, 0], [9, 0], [9, 9], [0, 9]], "Total", 0.9)], None

    fake = ModuleType("rapidocr_onnxruntime")
    fake.RapidOCR = RapidOCR
    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", fake)
    ocr_engine.cache_clear()
    try:
        grid = Image.new("RGB", (40, 20))
        assert [word.text for word in ocr_words(grid)] == ["Total"]
        assert [word.text for word in ocr_words(grid)] == ["Total"]
        assert ocr_lines(tmp_path / "order.png") == ["Total"]
    finally:
        ocr_engine.cache_clear()

    assert len(built) == 1
