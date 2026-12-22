"""Drive the real Fakturama. Open it on the test workspace with no editor open, then run
uv run pytest -m live, and do not touch the keyboard or mouse until it ends."""

import pytest
import win32api
import win32con
import win32gui

from image_to_cash.errors import UIFailed
from image_to_cash.fakturama.app import WM_INPUTLANGCHANGEREQUEST, connect, keyboard_language
from image_to_cash.fakturama.controls import field_after_label, find, wait_until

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
    wait_until(lambda: keyboard_language(window) == 0x0401, 3, "an Arabic keyboard")

    app.front()

    assert keyboard_language(window) == 0x0409


def new_order(app):
    app.front()
    find(app.main(), "Create: New Order", "Button").invoke()
    return app.editor("New Order")


def discard_new_order(app):
    """Close the New Order a test typed into: untick it in Save Parts, then OK (saves nothing)."""
    app.keys("^w")
    parts = wait_until(app.dialogs, 3, "Save Parts")[0]
    find(parts, "New Order", "ListItem").iface_selection_item.Select()
    app.keys(" ")  # UIA cannot read the tick; Space clears it, as seen on screen
    find(parts, "OK", "Button").invoke()
    wait_until(lambda: "*New Order" not in app.tabs(), 3, "the New Order to close")


def test_close_editor_closes_an_untouched_editor(app):
    new_order(app)

    app.close_editor("New Order")

    assert "New Order" not in app.tabs()


def test_type_and_paste_with_read_back(app):
    order = new_order(app)

    app.set_text(find(order, "Cust.Ref.", "Edit"), "WEB-2026-0714-A17")
    # Typing into the segmented Date field gave "Dec 21, 1420"; pasting works.
    app.set_text(field_after_label(order, "Date"), "Jul 14, 2026", paste=True)

    with pytest.raises(UIFailed, match="unsaved changes"):
        app.close_editor("New Order")
    discard_new_order(app)
    app.preflight()
