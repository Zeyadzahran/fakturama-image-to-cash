"""Drive the real Fakturama. Open it on the test workspace with no editor open, then run
uv run pytest -m live, and do not touch the keyboard or mouse until it ends."""

import pytest
import win32api
import win32con
import win32gui

from image_to_cash.fakturama.app import WM_INPUTLANGCHANGEREQUEST, connect, keyboard_language

pytestmark = pytest.mark.live


@pytest.fixture
def app():
    app = connect()
    app.preflight()
    return app


def test_screenshot_of_the_main_window(app, tmp_path):
    app.screenshot(tmp_path / "main.png")

    assert (tmp_path / "main.png").stat().st_size > 0


def test_front_switches_an_arabic_keyboard_to_english(app):
    app.main().set_focus()
    window = win32gui.GetForegroundWindow()
    arabic = win32api.LoadKeyboardLayout("00000401", win32con.KLF_ACTIVATE)
    win32api.PostMessage(window, WM_INPUTLANGCHANGEREQUEST, 0, arabic)

    app.front()

    assert keyboard_language(window) == 0x0409
