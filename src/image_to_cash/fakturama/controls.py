import math
import os
import time
from collections.abc import Callable

from pywinauto.base_wrapper import BaseWrapper
from pywinauto.uia_defines import NoPatternInterfaceError

from image_to_cash.errors import UIFailed

# Characters pywinauto reads as key syntax: "+" is Shift, "%" is Alt, "{" starts a key name.
SPECIAL_KEYS = set("+^%~(){}[]")

# Every wait lasts this many times longer: raise it on a slow machine, e.g. 2.
SLOW_SETTING = "IMAGE_TO_CASH_SLOW"
# Seconds a list must stay empty, or a Documents node missing, before the bot believes it.
# A false "not found" makes the bot create a second record, so absence is waited for and
# presence is not: rows or a node end the wait at once.
ABSENCE_WAIT = 10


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


def field_after_label(parent: BaseWrapper, label: str, control_type: str = "Edit") -> BaseWrapper:
    """A field with no name (No., Date, Price (gross)), found by the label on its left."""
    return right_of(find(parent, label, "Text"), parent.descendants(control_type=control_type))


def row_after_label(parent: BaseWrapper, label: str, count: int) -> list[BaseWrapper]:
    """The first count Edits right of label on its row, left to right: First and Last name."""
    box = find(parent, label, "Text").rectangle()
    middle = (box.top + box.bottom) // 2
    row = sorted(
        (
            edit
            for edit in parent.descendants(control_type="Edit")
            if edit.rectangle().left >= box.right
            and edit.rectangle().top <= middle <= edit.rectangle().bottom
        ),
        key=lambda edit: edit.rectangle().left,
    )
    if len(row) < count:
        raise UIFailed(f"{len(row)} fields right of {label!r}, expected {count}")
    return row[:count]


def combo_items(combo: BaseWrapper) -> list[str]:
    """The items of a combo, without the space Fakturama adds to some."""
    combo.expand()
    try:
        items = wait_until(lambda: combo.descendants(control_type="ListItem"), 2, "combo items")
        return [item.window_text().strip() for item in items]
    finally:
        combo.collapse()


def right_of(label: BaseWrapper, controls: list[BaseWrapper]) -> BaseWrapper:
    """The nearest control to the right of label, on the same row."""
    box = label.rectangle()
    middle = (box.top + box.bottom) // 2
    row = [
        (control, place)
        for control in controls
        if (place := control.rectangle()).left >= box.right and place.top <= middle <= place.bottom
    ]
    if not row:
        raise UIFailed(f"no field to the right of {label.window_text()!r}")
    return min(row, key=lambda pair: pair[1].left)[0]


def read_value(control: BaseWrapper) -> str:
    """What the field shows: its UIA Value, or its text if it has no Value."""
    try:
        return control.iface_value.CurrentValue
    except NoPatternInterfaceError:
        return control.window_text()


def escape_keys(text: str) -> str:
    """Key syntax that types text literally: "+49 30" becomes "{+}49 30"."""
    return "".join(f"{{{char}}}" if char in SPECIAL_KEYS else char for char in text)


def slowness() -> float:
    """The IMAGE_TO_CASH_SLOW factor, 1 when it is not set."""
    text = os.environ.get(SLOW_SETTING) or "1"
    try:
        factor = float(text)
    except ValueError:
        factor = math.nan
    if not (math.isfinite(factor) and factor > 0):
        raise UIFailed(f"{SLOW_SETTING} must be a number above 0, not {text!r}")
    return factor


def wait_until[T](condition: Callable[[], T], timeout: float, what: str) -> T:
    """Ask condition every quarter second until it gives a true value; stop after timeout.

    The timeout is scaled by IMAGE_TO_CASH_SLOW.
    """
    timeout *= slowness()
    deadline = time.monotonic() + timeout
    while not (result := condition()):
        if time.monotonic() > deadline:
            raise UIFailed(f"timed out after {timeout:g} s waiting for {what}")
        time.sleep(0.25)
    return result
