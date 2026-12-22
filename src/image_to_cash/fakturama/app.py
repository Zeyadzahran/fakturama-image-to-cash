import re
import time
from collections import Counter
from pathlib import Path

import win32api
import win32con
import win32gui
import win32process
from PIL import ImageGrab
from pywinauto import Desktop, keyboard, mouse
from pywinauto.base_wrapper import BaseWrapper
from pywinauto.findwindows import ElementAmbiguousError, ElementNotFoundError

from image_to_cash.errors import NotOffered, UIFailed
from image_to_cash.fakturama import clipboard
from image_to_cash.fakturama.controls import (
    ABSENCE_WAIT,
    combo_items,
    escape_keys,
    find,
    read_value,
    slowness,
    wait_until,
)
from image_to_cash.fakturama.grids import Grid, parse_row
from image_to_cash.fakturama.marks import Box, draw_marks

MAIN_TITLE = r"Fakturama - .*"
# The SWT class keeps a browser tab titled "Fakturama - ..." from counting as Fakturama.
MAIN_CLASS = "SWT_Window0"
# Helper windows Windows adds around the main one; they are not dialogs.
NOT_DIALOGS = {"SysShadow", "tooltips_class32"}
# The dialogs the bot opens and works in. Any other window with a title, such as Warning,
# Internal Error or Duplicate Contact, stops the run before a key or click goes into it.
SELECTOR = "Select the address"
PRODUCT_SELECTOR = "Select a product"
BOT_DIALOGS = {SELECTOR, PRODUCT_SELECTOR}
US_ENGLISH = "00000409"
WM_INPUTLANGCHANGEREQUEST = 0x0050
RELEASE_MODIFIERS = "{VK_SHIFT up}{VK_CONTROL up}{VK_MENU up}"
# Seconds between two pictures of a grid that looks empty.
EMPTY_RECHECK = 0.5
# More rows than any list the bot reads; past it, the copies never repeat and the read stops.
MAX_ROWS = 200
SAVE_BUTTON = "Save the current contents"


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

    def editor(self, title: str, timeout: float = 5) -> BaseWrapper:
        """The pane of the editor tab with this title, once it shows; a leading * is ignored."""

        def panes() -> list[BaseWrapper]:
            found = [
                pane
                for pane in self.main().descendants(control_type="Pane")
                if pane.window_text().lstrip("*") == title
            ]
            return found if len(found) == 1 else []

        # A new editor takes about 2.5 s to appear in UIA.
        return wait_until(panes, timeout, f"one {title!r} editor")[0]

    def show(self, title: str) -> BaseWrapper:
        """Click the tab of the editor named title, so its fields can be clicked, and return it."""
        tabs = [
            tab
            for tab in self.main().descendants(control_type="TabItem")
            if tab.window_text().lstrip("*") == title
        ]
        if len(tabs) != 1:
            raise UIFailed(f"{len(tabs)} tabs named {title!r} are open")
        self.front()
        self.click(tabs[0])
        return self.editor(title)

    def tabs(self) -> list[str]:
        return [tab.window_text() for tab in self.main().descendants(control_type="TabItem")]

    def preflight(self) -> None:
        """Stop unless Fakturama is in English, with no dialog and no unsaved or new editor open."""
        main = self.main()
        if not main.descendants(title="Create: New Order", control_type="Button"):
            raise UIFailed("no 'Create: New Order' button; Fakturama must be in English")
        if dialogs := [dialog.window_text() for dialog in self.dialogs()]:
            raise UIFailed(f"close these windows first: {dialogs}")
        tabs = self.tabs()
        # A stopped run can leave a New Order with nothing typed: no *, but a second one breaks
        # the run.
        if new := [tab for tab in tabs if tab.lstrip("*").startswith("New ")]:
            raise UIFailed(f"close these editors first, without saving: {new}")
        if unsaved := [tab for tab in tabs if tab.startswith("*")]:
            raise UIFailed(f"save or close these editors first: {unsaved}")

    def check_dialogs(self) -> None:
        """Stop if Fakturama shows a dialog the bot did not open, and leave it for a person.

        A window with no title is not a dialog: a combo's open list, the address type popup.
        """
        # A quick look with Win32 first; UIA, as preflight sees dialogs, has the last word.
        if not [title for title in titled_windows(self.pid) if title not in BOT_DIALOGS]:
            return
        for dialog in self.dialogs():
            title = dialog.window_text()
            if title and title not in BOT_DIALOGS:
                texts = [text.window_text() for text in dialog.descendants(control_type="Text")]
                message = " ".join(" ".join(texts).split()) or "no text"
                raise UIFailed(f"Fakturama shows the dialog {title!r}: {message}")

    def front(self, check_dialogs: bool = True) -> None:
        """Bring Fakturama to the front with an English keyboard, or stop.

        check_dialogs=False is for a screenshot, which must show an open dialog, not stop at it.
        """
        if check_dialogs:
            self.check_dialogs()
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
        self.check_dialogs()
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

    def click(self, control: BaseWrapper, double: bool = False) -> None:
        """A real mouse click, only while Fakturama is in front, so it lands on Fakturama."""
        if not self.in_front():
            raise UIFailed(f"another window is in front; did not click {control.window_text()!r}")
        self.check_dialogs()
        control.click_input(double=double)

    def click_at(self, point: tuple[int, int], double: bool = False) -> None:
        """A real mouse click at a screen point (a grid cell), only while Fakturama is in front."""
        if not self.in_front():
            raise UIFailed(f"another window is in front; did not click at {point}")
        self.check_dialogs()
        (mouse.double_click if double else mouse.click)(coords=point)

    def set_text(
        self,
        control: BaseWrapper,
        text: str,
        expected: str | None = None,
        paste: bool = False,
        commit: str = "{TAB}",
    ) -> None:
        """Replace the field's text, leave it to commit, and read it back; one retry, then stop.

        expected is what the field should show when Fakturama formats the value.
        commit is Tab, or Ctrl+Tab in a multi-line field where Tab is typed as text.
        """
        expected = text if expected is None else expected
        problem = ""
        for _attempt in range(2):
            self.click(control)
            # A click that misses (field scrolled away) must not type over another field.
            try:
                wait_until(control.has_keyboard_focus, 1, "the field to take the focus")
            except UIFailed as error:
                problem = str(error)
                continue
            self.keys("^a")
            if paste:
                clipboard.put(text)
                self.keys("^v")
            else:
                # Delete clears the selection when the new text is empty.
                self.keys(escape_keys(text) or "{DEL}")
            self.keys(commit)
            try:
                wait_until(
                    lambda: read_value(control) == expected, 1, f"the field to show {expected!r}"
                )
                return
            except UIFailed:
                problem = f"typed {text!r} but the field shows {read_value(control)!r}"
        raise UIFailed(problem)

    def select(self, combo: BaseWrapper, text: str) -> None:
        """Pick the combo item that reads text with real keys, then read the combo back.

        UIA's own select changes what the combo shows, but Fakturama loses it on Save.
        """
        items = combo_items(combo)
        if items.count(text) != 1:
            raise NotOffered(f"{items.count(text)} items {text!r} in the list {items}")
        self.click(combo)
        # A click that a dialog swallowed opens nothing; then the keys must not be typed.
        wait_until(combo.is_expanded, 1, "the list to open")
        self.keys("{HOME}" + "{DOWN}" * items.index(text) + "{ENTER}")
        wait_until(lambda: read_value(combo).strip() == text, 1, f"the combo to show {text!r}")

    def close_editor(self, title: str) -> None:
        """Close the editor in front, named title, if nothing in it is unsaved.

        Unsaved changes are never dropped: Fakturama's "Save Parts" is cancelled and the bot stops.
        """
        if dialogs := self.dialogs():
            raise UIFailed(f"close these windows first: {[d.window_text() for d in dialogs]}")

        # Count tabs by name: editors show their own inner tabs, so the total can stay the same.
        def open_count() -> int:
            return sum(tab.lstrip("*") == title for tab in self.tabs())

        before = open_count()
        self.keys("^w")
        wait_until(lambda: self.dialogs() or open_count() < before, 3, f"{title!r} to close")
        if dialogs := self.dialogs():
            find(dialogs[0], "Cancel", "Button").invoke()
            raise UIFailed(f"{title!r} has unsaved changes; left open ({dialogs[0].window_text()})")

    def copy_row(self) -> str:
        """Copy the selected grid row (Ctrl+C) and return the copied text."""
        # The marker shows a copy that silently did nothing: the clipboard would still hold it.
        marker = f"image-to-cash marker {time.monotonic_ns()}"
        clipboard.put(marker)
        self.keys("^c")
        try:
            return wait_until(lambda: (text := clipboard.get()) != marker and text, 2, "a copy")
        except UIFailed:
            # Ctrl+C with no row selected opens a modal Internal Error instead of copying.
            for dialog in self.dialogs():
                if dialog.window_text() == "Internal Error":
                    find(dialog, "OK", "Button").invoke()
                    raise UIFailed(
                        "the grid is unreadable: Ctrl+C gave an Internal Error"
                    ) from None
            raise UIFailed("Ctrl+C copied nothing") from None

    def grid(self, pane: BaseWrapper) -> Grid:
        """The grid as a screenshot shows it, taken while Fakturama is in front."""
        self.front()
        box = pane.rectangle()
        image = ImageGrab.grab(bbox=(box.left, box.top, box.right, box.bottom), all_screens=True)
        # A screenshot shows whatever is on top, so the picture counts only if Fakturama was.
        if not self.in_front():
            raise UIFailed("another window came in front while taking the grid's picture")
        return Grid.from_image(box.left, box.top, image)

    def read_rows(
        self, pane: BaseWrapper, columns: tuple[str, ...], click_column: str
    ) -> list[dict[str, str]]:
        """Every row of the grid, copied one at a time and read twice; [] for an empty grid.

        click_column is a header to click in, chosen so the click selects the whole row.
        """
        grid = self.grid_with_rows(pane)
        if grid is None:
            return []
        start = grid.point(0, click_column)
        first, second = self.copy_rows(start), self.copy_rows(start)
        # A click before the grid is ready can copy another list (seen in the address selector).
        if first != second:
            raise UIFailed(f"two reads of the grid differ: {first} and {second}")
        return [parse_row(text, columns) for text in first]

    def grid_with_rows(self, pane: BaseWrapper) -> Grid | None:
        """The grid once a picture shows a first row; None if it stays empty for ABSENCE_WAIT.

        Ctrl+C on an empty grid opens an Internal Error, so emptiness comes from the picture.
        Every picture has the grid's known header (Grid.from_image stops otherwise), so the
        grid is drawn. Right after a search, a click in the tree or a list's first opening, its
        rows can still be blank, and an empty answer makes the bot create a record: empty
        counts only when every picture for ABSENCE_WAIT (scaled by IMAGE_TO_CASH_SLOW) agrees.
        """
        deadline = time.monotonic() + ABSENCE_WAIT * slowness()
        grid = self.grid(pane)
        # At least two pictures, however short the wait.
        while grid.is_empty():
            time.sleep(EMPTY_RECHECK)
            grid = self.grid(pane)
            if grid.is_empty() and time.monotonic() >= deadline:
                return None
        return grid

    def copy_rows(self, start: tuple[int, int]) -> list[str]:
        """Copy from the first row down until a copy repeats, which means the last row.

        On the last row, Down stays there in most grids; in the Items table it wraps to the
        first row. A row equal to the one before it or to the first row ends the list early;
        the caller checks the count where it knows it (the lines of an order).
        """
        self.click_at(start)
        # The grid may be scrolled down; Ctrl+Home selects its first row.
        self.keys("^{HOME}")
        rows = [self.copy_row()]
        while len(rows) <= MAX_ROWS:
            self.keys("{DOWN}")
            text = self.copy_row()
            if text in (rows[-1], rows[0]):
                return rows
            rows.append(text)
        raise UIFailed(f"read {MAX_ROWS} rows and the last copy still changed")

    def edit_cell(
        self,
        pane: BaseWrapper,
        row: int,
        column: str,
        text: str,
        columns: tuple[str, ...],
        click_column: str = "Pos.",
    ) -> dict[str, str]:
        """Type text into one grid cell, then copy the row again and return it for checking."""
        grid = self.grid(pane)
        point = grid.point(row, column)
        self.click_at(point, double=True)

        # The open cell's editor is the one control UIA shows inside the grid, with live bounds.
        def editor() -> list[BaseWrapper]:
            return [
                edit
                for edit in pane.descendants(control_type="Edit")
                if (box := edit.rectangle()).left <= point[0] <= box.right
                and box.top <= point[1] <= box.bottom
            ]

        wait_until(editor, 2, f"the {column!r} cell editor")
        self.keys("^a" + (escape_keys(text) or "{DEL}") + "{ENTER}")
        self.click_at(grid.point(row, click_column))
        return parse_row(self.copy_row(), columns)

    def errors(self) -> str:
        """The text of Fakturama's Error view; "" while Fakturama has not opened it."""
        main = self.main()
        if not main.descendants(title="Error", control_type="TabItem"):
            return ""
        return read_value(find(find(main, "Error", "Tab"), None, "Edit"))

    def save(self, title: str) -> str:
        """Save the editor named title and return its new tab title, e.g. PO000009.

        A save counts only when both signs show: the tab loses its * and takes the document
        number, and Save turns disabled. Save is never pressed twice.
        """
        main = self.main()
        tabs = [
            tab
            for tab in main.descendants(control_type="TabItem")
            if tab.window_text().lstrip("*") == title
        ]
        if len(tabs) != 1:
            raise UIFailed(f"{len(tabs)} tabs named {title!r} are open")
        errors = self.error_text()
        self.front()
        # Once, Save did nothing until the editor's tab had been clicked.
        self.click(tabs[0])
        before = self.tabs()
        find(main, SAVE_BUTTON, "Button").invoke()

        def saved() -> str | None:
            now = self.tabs()
            # Counted, so a new title that another open tab already has still shows up.
            new = [tab for tab in Counter(now) - Counter(before) if not tab.startswith("*")]
            done = len(new) == 1 and f"*{title}" not in now
            return (
                new[0]
                if done and not find(self.main(), SAVE_BUTTON, "Button").is_enabled()
                else None
            )

        try:
            return wait_until(saved, 10, f"{title!r} to save")
        except UIFailed:
            # Pressing Save again could save twice; the Error view says why it failed.
            new_errors = self.error_text().removeprefix(errors).strip()
            raise UIFailed(
                f"no sign that {title!r} saved; Error view: {new_errors or 'nothing new'}"
            ) from None

    def error_text(self) -> str:
        """errors() for a report: an unreadable Error view must not hide the real failure."""
        try:
            return self.errors()
        except UIFailed as error:
            return f"(Error view unreadable: {error})"

    def screenshot(self, path: Path, marks: list[tuple[Box, str]] = ()) -> None:
        """Save the main window; marks are screen rectangles to box, with their labels."""
        # all_screens: a second monitor can sit at negative coordinates.
        box = self.main().rectangle()
        image = ImageGrab.grab(bbox=(box.left, box.top, box.right, box.bottom), all_screens=True)
        inside = [
            ((left - box.left, top - box.top, right - box.left, bottom - box.top), label)
            for (left, top, right, bottom), label in marks
            if box.left <= left < right <= box.right and box.top <= top < bottom <= box.bottom
        ]
        draw_marks(image, inside).save(path)


def titled_windows(pid: int) -> list[str]:
    """The titles of the process's visible top-level windows, but the main one. Win32 lists
    them in a few milliseconds, also the dialogs UIA shows inside the main window."""
    titles = []

    def collect(window: int, _: object) -> bool:
        if (
            win32gui.IsWindowVisible(window)
            and win32process.GetWindowThreadProcessId(window)[1] == pid
            and (title := win32gui.GetWindowText(window))
            and win32gui.GetClassName(window) not in NOT_DIALOGS
            and not re.fullmatch(MAIN_TITLE, title)
        ):
            titles.append(title)
        return True

    win32gui.EnumWindows(collect, None)
    return titles


def keyboard_language(window: int) -> int:
    """Language of the keyboard layout the window's thread uses, e.g. 0x0409 for US English."""
    thread = win32process.GetWindowThreadProcessId(window)[0]
    return win32api.GetKeyboardLayout(thread) & 0xFFFF
