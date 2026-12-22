from types import SimpleNamespace

import pytest

from image_to_cash.errors import NotOffered, UIFailed
from image_to_cash.fakturama.app import App


class Field:
    """An Edit that takes the focus only from the given click on, and shows what is typed."""

    def __init__(self, focus_from_click: int):
        self.focus_from_click = focus_from_click
        self.clicks = 0
        self.iface_value = SimpleNamespace(CurrentValue="")

    def has_keyboard_focus(self):
        return self.clicks >= self.focus_from_click


class FakeApp(App):
    def __init__(self, field):
        super().__init__(pid=0)
        self.field = field
        self.typed = []

    def click(self, control, double=False):
        control.clicks += 1

    def keys(self, keys, pause=0.03):
        self.typed.append(keys)
        if keys not in ("^a", "{TAB}"):
            self.field.iface_value.CurrentValue = keys


def test_a_click_that_misses_the_focus_is_tried_again():
    field = Field(focus_from_click=2)
    app = FakeApp(field)

    app.set_text(field, "Berlin")

    assert field.clicks == 2
    assert app.typed == ["^a", "Berlin", "{TAB}"]


def test_nothing_is_typed_if_the_field_never_takes_the_focus():
    field = Field(focus_from_click=3)
    app = FakeApp(field)

    with pytest.raises(UIFailed, match="the field to take the focus"):
        app.set_text(field, "Berlin")
    assert app.typed == []


@pytest.mark.parametrize(("text", "count"), [("C", 0), ("B", 2)])
def test_select_stops_unless_the_combo_offers_the_item_once(monkeypatch, text, count):
    monkeypatch.setattr("image_to_cash.fakturama.app.combo_items", lambda combo: ["A", "B", "B"])

    with pytest.raises(NotOffered, match=f"{count} items '{text}'"):
        App(pid=0).select(None, text)
