import pytest

from image_to_cash.errors import UIFailed
from image_to_cash.fakturama.controls import find


class FakeParent:
    """Stands in for a UIA element: descendants() returns whatever matches the criteria."""

    def __init__(self, controls):
        self.controls = controls

    def descendants(self, **criteria):
        return [c for c in self.controls if all(c.get(k) == v for k, v in criteria.items())]


EDIT = {"title": "Cust.Ref.", "control_type": "Edit"}


def test_find_returns_the_one_match():
    parent = FakeParent([EDIT, {"title": "Cust.Ref.", "control_type": "Text"}])

    assert find(parent, "Cust.Ref.", "Edit") is EDIT


def test_find_stops_when_nothing_matches():
    with pytest.raises(UIFailed, match="Edit 'Cust.Ref.' not found"):
        find(FakeParent([]), "Cust.Ref.", "Edit")


def test_find_stops_on_two_matches():
    with pytest.raises(UIFailed, match="2 of Edit 'Cust.Ref.' found"):
        find(FakeParent([EDIT, dict(EDIT)]), "Cust.Ref.", "Edit")
