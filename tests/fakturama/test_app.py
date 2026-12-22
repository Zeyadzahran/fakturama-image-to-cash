from types import SimpleNamespace

import pytest

from image_to_cash.errors import NotOffered, UIFailed
from image_to_cash.fakturama import app as app_module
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


class Window:
    """A window as UIA shows it: a title and the texts inside."""

    def __init__(self, title, texts=()):
        self.title = title
        self.texts = [SimpleNamespace(window_text=lambda text=text: text) for text in texts]

    def window_text(self):
        return self.title

    def descendants(self, control_type=None):
        return self.texts


@pytest.fixture
def dialogs(monkeypatch):
    """Set what Win32 and UIA show besides the main window, as a list of Windows."""
    shown = []
    monkeypatch.setattr(
        app_module, "titled_windows", lambda pid: [w.title for w in shown if w.title]
    )
    monkeypatch.setattr(App, "dialogs", lambda self: list(shown))
    return shown


def test_an_unexpected_dialog_stops_with_its_text(dialogs):
    dialogs.append(Window("Warning", ["There's already a follow-up", "of this document."]))

    with pytest.raises(UIFailed, match="dialog 'Warning': There's already a follow-up of this"):
        App(pid=0).check_dialogs()


def test_the_bots_selectors_and_untitled_windows_are_not_dialogs(dialogs, monkeypatch):
    dialogs += [Window("Select the address"), Window("Select a product"), Window("")]

    App(pid=0).check_dialogs()


def test_uia_decides_when_win32_sees_a_titled_window(dialogs, monkeypatch):
    # Win32 sees a title that UIA shows as no dialog, e.g. a window closing.
    monkeypatch.setattr(app_module, "titled_windows", lambda pid: ["Internal Error"])

    App(pid=0).check_dialogs()


class Control:
    def __init__(self):
        self.clicked = False

    def window_text(self):
        return "Save"

    def click_input(self, double=False):
        self.clicked = True


@pytest.mark.parametrize(
    "action",
    [
        lambda app: app.keys("^a"),
        lambda app: app.click(Control()),
        lambda app: app.click_at((10, 10)),
        lambda app: app.front(),
    ],
)
def test_no_key_click_or_focus_goes_into_an_unexpected_dialog(dialogs, monkeypatch, action):
    dialogs.append(Window("Net values are used!"))
    app = App(pid=0)
    monkeypatch.setattr(app, "in_front", lambda: True)
    monkeypatch.setattr(app, "main", lambda: pytest.fail("Fakturama was brought to the front"))
    monkeypatch.setattr(app_module.keyboard, "parse_keys", lambda *a, **k: pytest.fail("typed"))
    monkeypatch.setattr(app_module.mouse, "click", lambda **k: pytest.fail("clicked"))

    with pytest.raises(UIFailed, match="dialog 'Net values are used!'"):
        action(app)


def test_a_screenshot_brings_fakturama_to_the_front_despite_a_dialog(dialogs, monkeypatch):
    dialogs.append(Window("Internal Error"))
    app = App(pid=0)
    focused = []
    monkeypatch.setattr(app, "main", lambda: SimpleNamespace(set_focus=lambda: focused.append(1)))
    monkeypatch.setattr(app, "in_front", lambda: True)
    monkeypatch.setattr(app_module, "keyboard_language", lambda window: 0x0409)
    monkeypatch.setattr(app_module.win32api, "PostMessage", lambda *args: None)

    app.front(check_dialogs=False)

    assert focused == [1]


@pytest.mark.parametrize(
    ("tabs", "message"),
    [
        (["Documents", "New Order"], r"without saving: \['New Order'\]"),
        (["*New Debtor", "New product"], r"without saving: \['\*New Debtor', 'New product'\]"),
        (["*PO000012"], r"save or close these editors first: \['\*PO000012'\]"),
    ],
)
def test_preflight_stops_at_a_new_or_unsaved_editor(dialogs, monkeypatch, tabs, message):
    app = App(pid=0)
    main = SimpleNamespace(descendants=lambda **kwargs: ["Create: New Order"])
    monkeypatch.setattr(app, "main", lambda: main)
    monkeypatch.setattr(app, "tabs", lambda: tabs)

    with pytest.raises(UIFailed, match=message):
        app.preflight()


def test_preflight_passes_saved_editors(dialogs, monkeypatch):
    app = App(pid=0)
    main = SimpleNamespace(descendants=lambda **kwargs: ["Create: New Order"])
    monkeypatch.setattr(app, "main", lambda: main)
    monkeypatch.setattr(app, "tabs", lambda: ["Documents", "PO000012", "INV000007"])

    app.preflight()
