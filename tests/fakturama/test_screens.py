from decimal import ROUND_HALF_UP, Decimal

import pytest

from image_to_cash.errors import UIFailed
from image_to_cash.fakturama import screens as screens_module
from image_to_cash.fakturama.screens import Screens
from image_to_cash.order.model import Item

REFERENCE = "WEB-2026-0714-A17"


class Control:
    def __init__(self, text, control_type):
        self.text, self.control_type = text, control_type

    def window_text(self):
        return self.text


class DocumentsView:
    """The Documents view: its tree shows the nodes only from the given look at it on."""

    def __init__(self, nodes, shown_from_look=1):
        self.nodes = [Control(name, "TreeItem") for name in nodes]
        self.shown_from_look = shown_from_look
        self.looks = 0
        self.search = Control("", "Edit")

    def descendants(self, title=None, control_type=None):
        if control_type == "Edit":
            return [self.search]
        self.looks += 1
        shown = self.nodes if self.looks >= self.shown_from_look else []
        return [node for node in shown if title in (None, node.text)]


class FakeApp:
    """Records clicks and searches; each grid read returns the next list of rows."""

    def __init__(self, reads):
        self.reads = list(reads)
        self.calls = []

    def click(self, control):
        self.calls.append(f"click {control.text}")

    def set_text(self, control, text, commit):
        self.calls.append(f"search {text!r}")

    def read_rows(self, pane, columns, click_column):
        self.calls.append("read")
        return self.reads.pop(0)


def row(number, reference=REFERENCE):
    icon = "ICON_ORDER" if number.startswith("PO") else "ICON_INVOICE"
    return {"Icon": icon, "Document": number, "Cust.Ref.": reference}


def documents(monkeypatch, view, reads):
    app = FakeApp(reads)
    screens = Screens(app)
    monkeypatch.setattr(screens_module, "ABSENCE_WAIT", 1)
    monkeypatch.setattr(screens_module, "grid_pane", lambda parent: "grid")
    monkeypatch.setattr(Screens, "open_view", lambda self, name: view)
    return screens, app


def test_a_tree_that_shows_its_lists_late_is_waited_for(monkeypatch):
    view = DocumentsView(["Invoices", "Orders"], shown_from_look=3)
    screens, app = documents(monkeypatch, view, [[row("INV000001")], [row("PO000001")]])

    found = screens.find_documents(REFERENCE)

    assert found == {"Orders": [row("PO000001")], "Invoices": [row("INV000001")]}
    assert "click Orders" in app.calls


def test_a_new_workspace_has_no_list_once_documents_is_proven_empty(monkeypatch):
    screens, app = documents(monkeypatch, DocumentsView([]), [[]])

    assert screens.find_documents(REFERENCE) == {"Orders": [], "Invoices": []}
    # The unfiltered list was read: the search was cleared, and nothing was clicked.
    assert app.calls == ["search ''", "read"]


def test_documents_listed_while_the_tree_shows_no_list_stops(monkeypatch):
    screens, app = documents(monkeypatch, DocumentsView([]), [[row("PO000001")]])

    with pytest.raises(UIFailed, match="its tree shows no list"):
        screens.find_documents(REFERENCE)


def test_a_list_missing_beside_other_nodes_is_empty(monkeypatch):
    view = DocumentsView(["This transaction", "Orders"])
    screens, app = documents(monkeypatch, view, [[row("PO000001")]])

    found = screens.find_documents(REFERENCE)

    assert found == {"Orders": [row("PO000001")], "Invoices": []}
    assert app.calls == ["click Orders", f"search {REFERENCE!r}", "read"]


def test_only_the_exact_reference_counts(monkeypatch):
    view = DocumentsView(["Invoices", "Orders"])
    longer = row("PO000002", REFERENCE + "9")
    screens, app = documents(monkeypatch, view, [[], [row("PO000001"), longer]])

    assert screens.find_documents(REFERENCE)["Orders"] == [row("PO000001")]


class ItemsApp:
    """An Items line whose product keeps the net price its rounded gross price gave."""

    def __init__(self, stored_net):
        self.qty, self.price = Decimal("1"), stored_net
        self.typed = []

    def show(self, title):
        return title

    def edit_cell(self, pane, index, column, text, columns):
        self.typed.append(column)
        if column == "Qty.":
            self.qty = Decimal(text)
        elif column == "U.Price":
            self.price = Decimal(text)
        line = (self.qty * self.price).quantize(Decimal("0.01"), ROUND_HALF_UP)
        return {
            "Item No.": "PEN-01",
            "U.Price": f"EUR {self.price.quantize(Decimal('0.01'), ROUND_HALF_UP)}",
            "Price": f"EUR {line}",
        }


def test_a_price_that_only_looks_equal_is_typed(monkeypatch):
    # 9.99 net, saved as 11.89 gross, comes back as 9.9916: shown as 9.99, but 4 x it is 39.97.
    app = ItemsApp(Decimal("11.89") / Decimal("1.19"))
    monkeypatch.setattr(screens_module, "items_pane", lambda editor: "items")
    item = Item(
        sku="PEN-01",
        description="Pen",
        quantity=Decimal("4"),
        unit="pcs",
        unit_net=Decimal("9.99"),
        discount_pct=Decimal("0"),
        vat_pct=Decimal("19"),
        line_net=Decimal("39.96"),
    )

    row = Screens(app).set_line(0, item)

    assert app.typed == ["Qty.", "U.Price"]
    assert row["Price"] == "EUR 39.96"
