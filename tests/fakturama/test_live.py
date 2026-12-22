"""Drive the real Fakturama. Open it on the test workspace with no editor open, then run
uv run pytest -m live, and do not touch the keyboard or mouse until it ends."""

import pytest

from image_to_cash.fakturama.app import connect

pytestmark = pytest.mark.live


@pytest.fixture
def app():
    app = connect()
    app.preflight()
    return app


def test_screenshot_of_the_main_window(app, tmp_path):
    app.screenshot(tmp_path / "main.png")

    assert (tmp_path / "main.png").stat().st_size > 0
