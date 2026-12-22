import time
from pathlib import Path

import win32api
import win32con
import win32gui
import win32process
from PIL import ImageGrab
from pywinauto import Desktop, keyboard
from pywinauto.base_wrapper import BaseWrapper
from pywinauto.findwindows import ElementAmbiguousError, ElementNotFoundError

from image_to_cash.errors import UIFailed
from image_to_cash.fakturama.controls import wait_until

MAIN_TITLE = r"Fakturama - .*"
# The SWT class keeps a browser tab titled "Fakturama - ..." from counting as Fakturama.
MAIN_CLASS = "SWT_Window0"
# Helper windows Windows adds around the main one; they are not dialogs.
NOT_DIALOGS = {"SysShadow", "tooltips_class32"}
US_ENGLISH = "00000409"
WM_INPUTLANGCHANGEREQUEST = 0x0050
RELEASE_MODIFIERS = "{VK_SHIFT up}{VK_CONTROL up}{VK_MENU up}"


def connect() -> "App":
    """The running Fakturama; stop if none or more than one is open."""
    windows = Desktop(backend="uia").windows(title_re=MAIN_TITLE, class_name=MAIN_CLASS)
    if len(windows) != 1:
        raise UIFailed("Fakturama is not open" if not windows else "two Fakturama windows are open")
    return App(windows[0].process_id())


class App:
    """One Fakturama process. Controls are looked up again on each call, never kept."""

    def __init__(self, pid: int) -> None:
        self.pid = pid

    def main(self) -> BaseWrapper:
        window = Desktop(backend="uia").window(
            process=self.pid, title_re=MAIN_TITLE, class_name=MAIN_CLASS
        )
        try:
            return window.wrapper_object()
        except (ElementNotFoundError, ElementAmbiguousError) as error:
            raise UIFailed(f"cannot find the Fakturama window: {error!r}") from error

    def dialogs(self) -> list[BaseWrapper]:
        """Every other open window, also those inside the main one (the follow-up Warning)."""
        main = self.main()
        top = [
            window
            for window in Desktop(backend="uia").windows(process=self.pid)
            if window.handle != main.handle and window.element_info.class_name not in NOT_DIALOGS
        ]
        return top + main.children(control_type="Window")

    def editor(self, title: str) -> BaseWrapper:
        """The pane of the editor tab with this title; a leading * (unsaved) is ignored."""
        panes = [
            pane
            for pane in self.main().descendants(control_type="Pane")
            if pane.window_text().lstrip("*") == title
        ]
        if len(panes) != 1:
            raise UIFailed(f"{len(panes)} editors named {title!r} are open")
        return panes[0]

    def preflight(self) -> None:
        """Stop unless Fakturama is in English, with no dialog and no unsaved editor open."""
        main = self.main()
        if not main.descendants(title="Create: New Order", control_type="Button"):
            raise UIFailed("no 'Create: New Order' button; Fakturama must be in English")
        if dialogs := [dialog.window_text() for dialog in self.dialogs()]:
            raise UIFailed(f"close these windows first: {dialogs}")
        tabs = [tab.window_text() for tab in main.descendants(control_type="TabItem")]
        if unsaved := [tab for tab in tabs if tab.startswith("*")]:
            raise UIFailed(f"save or close these editors first: {unsaved}")

    def front(self) -> None:
        """Bring Fakturama to the front with an English keyboard, or stop."""
        self.main().set_focus()
        wait_until(self.in_front, 3, "Fakturama in front")
        # An Arabic layout turns typed text into Arabic letters and breaks Ctrl+A.
        window = win32gui.GetForegroundWindow()
        english = win32api.LoadKeyboardLayout(US_ENGLISH, win32con.KLF_ACTIVATE)
        win32api.PostMessage(window, WM_INPUTLANGCHANGEREQUEST, 0, english)
        wait_until(lambda: keyboard_language(window) == 0x0409, 3, "an English keyboard")

    def in_front(self) -> bool:
        window = win32gui.GetForegroundWindow()
        return win32process.GetWindowThreadProcessId(window)[1] == self.pid

    def keys(self, keys: str, pause: float = 0.03) -> None:
        """Type pywinauto key syntax, checking before every key that Fakturama is in front."""
        actions = keyboard.parse_keys(keys, with_spaces=True, with_tabs=True, with_newlines=True)
        try:
            for action in actions:
                if not self.in_front():
                    raise UIFailed(f"another window is in front; stopped while typing {keys!r}")
                action.run()
                time.sleep(pause)
        except BaseException:
            # A stop in the middle of "^a" must not leave Ctrl held down.
            keyboard.send_keys(RELEASE_MODIFIERS)
            raise

    def screenshot(self, path: Path) -> None:
        # all_screens: a second monitor can sit at negative coordinates.
        box = self.main().rectangle()
        image = ImageGrab.grab(bbox=(box.left, box.top, box.right, box.bottom), all_screens=True)
        image.save(path)


def keyboard_language(window: int) -> int:
    """Language of the keyboard layout the window's thread uses, e.g. 0x0409 for US English."""
    thread = win32process.GetWindowThreadProcessId(window)[0]
    return win32api.GetKeyboardLayout(thread) & 0xFFFF
