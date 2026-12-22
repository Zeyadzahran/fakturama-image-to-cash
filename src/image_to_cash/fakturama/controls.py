import time
from collections.abc import Callable

from pywinauto.base_wrapper import BaseWrapper

from image_to_cash.errors import UIFailed

# Characters pywinauto reads as key syntax: "+" is Shift, "%" is Alt, "{" starts a key name.
SPECIAL_KEYS = set("+^%~(){}[]")


def find(
    parent: BaseWrapper, name: str | None = None, control_type: str | None = None
) -> BaseWrapper:
    """The one control under parent with this name and type; none or two is an error."""
    criteria = {"title": name, "control_type": control_type}
    found = parent.descendants(**{key: value for key, value in criteria.items() if value})
    if len(found) != 1:
        what = f"{control_type or 'control'} {name!r}"
        raise UIFailed(f"{what} not found" if not found else f"{len(found)} of {what} found")
    return found[0]


def escape_keys(text: str) -> str:
    """Key syntax that types text literally: "+49 30" becomes "{+}49 30"."""
    return "".join(f"{{{char}}}" if char in SPECIAL_KEYS else char for char in text)


def wait_until[T](condition: Callable[[], T], timeout: float, what: str) -> T:
    """Ask condition every quarter second until it gives a true value; stop after timeout."""
    deadline = time.monotonic() + timeout
    while not (result := condition()):
        if time.monotonic() > deadline:
            raise UIFailed(f"timed out after {timeout} s waiting for {what}")
        time.sleep(0.25)
    return result
