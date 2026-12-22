from pathlib import Path

from PIL import ImageGrab
from pywinauto import Desktop
from pywinauto.base_wrapper import BaseWrapper
from pywinauto.findwindows import ElementAmbiguousError, ElementNotFoundError

from image_to_cash.errors import UIFailed

MAIN_TITLE = r"Fakturama - .*"
# The SWT class keeps a browser tab titled "Fakturama - ..." from counting as Fakturama.
MAIN_CLASS = "SWT_Window0"
# Helper windows Windows adds around the main one; they are not dialogs.
NOT_DIALOGS = {"SysShadow", "tooltips_class32"}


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

    def screenshot(self, path: Path) -> None:
        # all_screens: a second monitor can sit at negative coordinates.
        box = self.main().rectangle()
        image = ImageGrab.grab(bbox=(box.left, box.top, box.right, box.bottom), all_screens=True)
        image.save(path)
