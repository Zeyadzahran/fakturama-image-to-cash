from types import SimpleNamespace

import pytest

from image_to_cash.errors import UIFailed
from image_to_cash.fakturama.app import App
from image_to_cash.fakturama.controls import escape_keys, find, right_of, slowness, wait_until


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


@pytest.mark.parametrize(
    ("text", "keys"),
    [
        ("+49 30 5550 1420", "{+}49 30 5550 1420"),
        ("19%", "19{%}"),
        ("Northstar (Berlin)", "Northstar {(}Berlin{)}"),
        ("marta.klein@example.test", "marta.klein@example.test"),
    ],
)
def test_escape_keys_types_text_literally(text, keys):
    assert escape_keys(text) == keys


class Key:
    def __init__(self, name, pressed):
        self.name, self.pressed = name, pressed

    def run(self):
        self.pressed.append(self.name)


def test_keys_stop_at_the_key_where_another_window_comes_in_front(monkeypatch):
    pressed, sent = [], []
    in_front = iter([True, False])
    monkeypatch.setattr(App, "in_front", lambda self: next(in_front))
    monkeypatch.setattr(
        "pywinauto.keyboard.parse_keys", lambda keys, **_: [Key(k, pressed) for k in keys]
    )
    monkeypatch.setattr("pywinauto.keyboard.send_keys", sent.append)

    with pytest.raises(UIFailed, match="another window is in front"):
        App(pid=1).keys("ab", pause=0)
    assert pressed == ["a"]
    assert sent == ["{VK_SHIFT up}{VK_CONTROL up}{VK_MENU up}"]


def test_wait_until_returns_the_first_true_answer():
    answers = iter([None, [], "dialog"])

    assert wait_until(lambda: next(answers), timeout=5, what="a dialog") == "dialog"


def test_wait_until_stops_after_the_timeout():
    with pytest.raises(UIFailed, match="waiting for a dialog"):
        wait_until(lambda: None, timeout=0.3, what="a dialog")


def test_a_slow_machine_setting_makes_every_wait_longer(monkeypatch):
    monkeypatch.setenv("IMAGE_TO_CASH_SLOW", "2.5")

    with pytest.raises(UIFailed, match="timed out after 0.5 s"):
        wait_until(lambda: None, timeout=0.2, what="a dialog")


def test_without_the_slow_setting_waits_keep_their_length(monkeypatch):
    monkeypatch.delenv("IMAGE_TO_CASH_SLOW", raising=False)

    assert slowness() == 1


@pytest.mark.parametrize("value", ["fast", "0", "-1", "nan", "inf"])
def test_a_slow_setting_that_is_not_a_positive_number_stops(monkeypatch, value):
    monkeypatch.setenv("IMAGE_TO_CASH_SLOW", value)

    with pytest.raises(UIFailed, match="IMAGE_TO_CASH_SLOW must be a number above 0"):
        wait_until(lambda: True, timeout=1, what="a dialog")


class Box:
    """Stands in for a UIA element with a position on screen."""

    def __init__(self, name, left, top, right, bottom):
        self.name = name
        self.place = SimpleNamespace(left=left, top=top, right=right, bottom=bottom)

    def rectangle(self):
        return self.place

    def window_text(self):
        return self.name


def test_right_of_picks_the_nearest_field_on_the_label_row():
    label = Box("Date", 10, 100, 50, 120)
    date = Box("date field", 60, 98, 160, 122)
    mode = Box("Net or Gross", 170, 98, 240, 122)
    left = Box("No. field", 0, 98, 8, 122)
    below = Box("Cust.Ref. field", 60, 130, 160, 152)

    assert right_of(label, [mode, below, date, left]) is date


def test_right_of_stops_when_the_row_is_empty():
    with pytest.raises(UIFailed, match="no field to the right of 'Date'"):
        right_of(Box("Date", 10, 100, 50, 120), [Box("below", 60, 130, 160, 152)])


class FakeClipboard:
    """The clipboard as Ctrl+C leaves it: the copied row, or the marker when the copy failed."""

    def __init__(self, copied):
        self.text, self.copied = "", copied

    def put(self, text):
        self.text = text

    def get(self):
        return self.text


def fake_copy(monkeypatch, copied, dialogs=()):
    board = FakeClipboard(copied)

    def keys(self, keys):
        if copied is not None:
            board.text = copied

    monkeypatch.setattr("image_to_cash.fakturama.app.clipboard", board)
    monkeypatch.setattr(App, "keys", keys)
    monkeypatch.setattr(App, "dialogs", lambda self: list(dialogs))


def test_copy_row_returns_the_copied_text(monkeypatch):
    fake_copy(monkeypatch, "PO000001\tWEB-2026-0714-A17")

    assert App(pid=1).copy_row() == "PO000001\tWEB-2026-0714-A17"


def test_copy_row_stops_when_the_marker_is_still_there(monkeypatch):
    fake_copy(monkeypatch, None)

    with pytest.raises(UIFailed, match="copied nothing"):
        App(pid=1).copy_row()


@pytest.mark.parametrize("after_last", ["stays", "wraps"])
def test_copy_rows_ends_on_the_last_row(monkeypatch, after_last):
    shown = ["line 1", "line 2", "line 3"]
    at = iter([0, 1, 2, 2 if after_last == "stays" else 0])
    monkeypatch.setattr(App, "click_at", lambda self, point: None)
    monkeypatch.setattr(App, "keys", lambda self, keys: None)
    monkeypatch.setattr(App, "copy_row", lambda self: shown[next(at)])

    assert App(pid=1).copy_rows((0, 0)) == shown


def test_copy_rows_stops_when_the_copies_never_repeat(monkeypatch):
    rows = iter(range(1000))
    monkeypatch.setattr(App, "click_at", lambda self, point: None)
    monkeypatch.setattr(App, "keys", lambda self, keys: None)
    monkeypatch.setattr(App, "copy_row", lambda self: f"row {next(rows)}")

    with pytest.raises(UIFailed, match="read 200 rows"):
        App(pid=1).copy_rows((0, 0))


class FakeGrid:
    def __init__(self, empty):
        self.empty = empty

    def is_empty(self):
        return self.empty

    def point(self, row, column):
        return (100, 200)


def fake_rows(monkeypatch, copies, empty=(False,), absence_wait=0):
    """Each Ctrl+C returns the next text in copies; clicks and Down do nothing.

    empty: what each picture of the grid shows, in order.
    """
    texts, pictures = iter(copies), iter(empty)
    monkeypatch.setattr("image_to_cash.fakturama.app.EMPTY_RECHECK", 0)
    monkeypatch.setattr("image_to_cash.fakturama.app.ABSENCE_WAIT", absence_wait)
    monkeypatch.setattr(App, "grid", lambda self, pane: FakeGrid(next(pictures)))
    monkeypatch.setattr(App, "click_at", lambda self, point: None)
    monkeypatch.setattr(App, "keys", lambda self, keys: None)
    monkeypatch.setattr(App, "copy_row", lambda self: next(texts))


def test_read_rows_copies_until_a_row_repeats_and_reads_twice(monkeypatch):
    fake_rows(monkeypatch, ["a\t1", "b\t2", "b\t2"] * 2)

    rows = App(pid=1).read_rows(pane=None, columns=("name", "n"), click_column="name")

    assert rows == [{"name": "a", "n": "1"}, {"name": "b", "n": "2"}]


def test_read_rows_stops_when_the_two_reads_differ(monkeypatch):
    fake_rows(monkeypatch, ["a\t1", "a\t1", "b\t2", "b\t2"])

    with pytest.raises(UIFailed, match="two reads of the grid differ"):
        App(pid=1).read_rows(pane=None, columns=("name", "n"), click_column="name")


def test_read_rows_never_copies_an_empty_grid(monkeypatch):
    fake_rows(monkeypatch, [], empty=(True, True))

    assert App(pid=1).read_rows(pane=None, columns=("name", "n"), click_column="name") == []


def test_read_rows_looks_again_when_the_grid_was_blank_for_a_moment(monkeypatch):
    fake_rows(monkeypatch, ["a\t1", "a\t1"] * 2, empty=(True, False))

    rows = App(pid=1).read_rows(pane=None, columns=("name", "n"), click_column="name")

    assert rows == [{"name": "a", "n": "1"}]


def test_rows_that_show_late_are_read_not_taken_for_an_empty_grid(monkeypatch):
    # Blank for several pictures, as a slow machine shows a list after a search.
    fake_rows(monkeypatch, ["a\t1", "a\t1"] * 2, empty=(True,) * 5 + (False,), absence_wait=60)

    rows = App(pid=1).read_rows(pane=None, columns=("name", "n"), click_column="name")

    assert rows == [{"name": "a", "n": "1"}]


def test_a_grid_counts_as_empty_only_after_the_whole_wait(monkeypatch):
    clock = iter(range(100))
    monkeypatch.setattr("image_to_cash.fakturama.app.time.monotonic", lambda: next(clock))
    monkeypatch.setattr("image_to_cash.fakturama.app.time.sleep", lambda seconds: None)
    pictures = []

    def grid(self, pane):
        pictures.append(pane)
        return FakeGrid(True)

    monkeypatch.setattr(App, "grid", grid)
    monkeypatch.setenv("IMAGE_TO_CASH_SLOW", "2")

    assert App(pid=1).read_rows(pane="pane", columns=("name",), click_column="name") == []
    # The clock moves one second per picture: 10 s, twice as long on this slow machine.
    assert len(pictures) == 21
