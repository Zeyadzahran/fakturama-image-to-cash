from pywinauto.base_wrapper import BaseWrapper

from image_to_cash.errors import UIFailed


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
