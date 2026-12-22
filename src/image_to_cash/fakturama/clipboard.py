import pywintypes
import win32clipboard

from image_to_cash.fakturama.controls import wait_until


def put(text: str) -> None:
    """Replace the clipboard with text, for fields that take a paste but not typing (Date)."""
    wait_until(open_clipboard, 1, "the clipboard")
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
    finally:
        win32clipboard.CloseClipboard()


def open_clipboard() -> bool:
    # Another program may hold the clipboard for a moment.
    try:
        win32clipboard.OpenClipboard()
    except pywintypes.error:
        return False
    return True
