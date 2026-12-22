from datetime import date
from pathlib import Path

from pywinauto.base_wrapper import BaseWrapper

from image_to_cash.errors import UIFailed
from image_to_cash.fakturama.app import App
from image_to_cash.fakturama.controls import (
    field_after_label,
    find,
    read_value,
    right_of,
    wait_until,
)
from image_to_cash.fakturama.formats import fakturama_date
from image_to_cash.fakturama.grids import ADDRESSES, DOCUMENTS, parse_row

NEW_ORDER = "New Order"
SELECTOR = "Select the address"
ADDRESS_TABS = ("Invoice addr.", "Delivery addr.")

# What UIA shows inside a NatTable grid: its scroll bars and nothing else.
SCROLL_PARTS = {"ScrollBar", "Button", "Thumb"}
# The icon of a Documents row tells an Order from an Invoice.
ICONS = {"Orders": "ICON_ORDER", "Invoices": "ICON_INVOICE"}


class Screens:
    """The Fakturama screens the flow uses. Each action checks its result or raises UIFailed."""

    def __init__(self, app: App) -> None:
        self.app = app

    def screenshot(self, path: Path) -> None:
        # A screen grab shows whatever is on top, so Fakturama comes to the front first.
        self.app.front()
        self.app.screenshot(path)

    def find_documents(self, reference: str) -> dict[str, list[dict[str, str]]]:
        """The Orders and the Invoices whose Cust.Ref. is exactly reference."""
        app = self.app
        app.front()
        app.click(find(app.main(), "Documents", "Text"))
        view = wait_until(
            lambda: app.main().descendants(title="Documents", control_type="Tab"), 5, "Documents"
        )[0]
        found = {}
        for node in ("Orders", "Invoices"):
            app.click(find(view, node, "TreeItem"))
            # The search stays when another list is picked, so it is typed for each list.
            app.set_text(find(view, None, "Edit"), reference, commit="")
            rows = app.read_rows(grid_pane(view), DOCUMENTS, "Document")
            # Right after a click on another list, the grid can still show the old one.
            if wrong := [
                row["Document"] for row in rows if not row["Icon"].startswith(ICONS[node])
            ]:
                raise UIFailed(f"the {node} list shows other documents: {wrong}")
            # Search also matches part of a reference, and other columns.
            found[node] = [row for row in rows if row["Cust.Ref."] == reference]
        app.set_text(find(view, None, "Edit"), "", commit="")
        return found

    def new_order(self) -> str:
        """Open a New Order and return the No. Fakturama proposes."""
        self.app.front()
        find(self.app.main(), "Create: New Order", "Button").invoke()
        return read_value(field_after_label(self.app.editor(NEW_ORDER), "No."))

    def fill_order_header(self, order_date: date, reference: str) -> None:
        app = self.app
        editor = app.editor(NEW_ORDER)
        # Typing into the segmented Date field scrambles it; pasting works.
        app.set_text(field_after_label(editor, "Date"), fakturama_date(order_date), paste=True)
        app.set_text(find(editor, "Cust.Ref.", "Edit"), reference)
        app.select(field_after_label(editor, "Date", "ComboBox"), "Net")

    def read_order_header(self) -> dict[str, str]:
        editor = self.app.editor(NEW_ORDER)
        return {
            "No.": read_value(field_after_label(editor, "No.")),
            "Date": read_value(field_after_label(editor, "Date")),
            "Cust.Ref.": read_value(find(editor, "Cust.Ref.", "Edit")),
            "Price mode": read_value(field_after_label(editor, "Date", "ComboBox")).strip(),
            "VAT": read_value(find(editor, "VAT", "ComboBox")).strip(),
        }

    def search_addresses(self, company: str) -> list[dict[str, str]]:
        """Open the Order's address selector, search for company, and read every row."""
        app = self.app
        before = {dialog.handle for dialog in app.dialogs()}
        app.front()
        app.click(address_icons(app.editor(NEW_ORDER))[0])
        wait_until(
            lambda: [d for d in self.selectors() if d.handle not in before], 10, "the selector"
        )
        # set_text waits for the search field to take the focus: a search typed too early once
        # filtered nothing, and another Debtor was copied.
        app.set_text(find(self.selector(), None, "Edit"), company, commit="")
        return app.read_rows(grid_pane(self.selector()), ADDRESSES, "Company")

    def pick_address(self, index: int, row: dict[str, str]) -> None:
        """Select the row at index of the open selector, check it is row, and press OK."""
        app = self.app
        pane = grid_pane(self.selector())
        # Reading the rows moved the selection down, and a long list scrolls with it.
        app.click_at(app.grid(pane).point(0, "Company"))
        app.keys("^{HOME}")
        app.click_at(app.grid(pane).point(index, "Company"))
        if (copied := parse_row(app.copy_row(), ADDRESSES)) != row:
            raise UIFailed(f"clicked {copied['No.']} instead of {row['No.']}")
        find(self.selector(), "OK", "Button").invoke()
        wait_until(lambda: not self.selectors(), 5, "the selector to close")

    def cancel_selector(self) -> None:
        find(self.selector(), "Cancel", "Button").invoke()
        wait_until(lambda: not self.selectors(), 5, "the selector to close")

    def selectors(self) -> list[BaseWrapper]:
        return [dialog for dialog in self.app.dialogs() if dialog.window_text() == SELECTOR]

    def selector(self) -> BaseWrapper:
        if len(found := self.selectors()) != 1:
            raise UIFailed(f"{len(found)} address selectors are open")
        return found[0]

    def order_addresses(self) -> dict[str, str]:
        """The text of the Order's Invoice and Delivery address tabs; "" for a missing tab."""
        app = self.app
        editor = app.editor(NEW_ORDER)
        shown = {}
        for name in ADDRESS_TABS:
            if not (tab := editor.descendants(title=name, control_type="TabItem")):
                shown[name] = ""
                continue
            app.click(tab[0])
            # UIA shows the text of an address tab only once it is selected; until then the
            # text box can still be the other tab's.
            wait_until(tab[0].is_selected, 2, f"the {name} tab")
            shown[name] = wait_until(lambda: read_value(self.address_box(editor)), 2, name)
        return shown

    @staticmethod
    def address_box(editor: BaseWrapper) -> BaseWrapper:
        return right_of(address_icons(editor)[0], editor.descendants(control_type="Edit"))


def address_icons(editor: BaseWrapper) -> list[BaseWrapper]:
    """The two unnamed icons under Addresses, top first: select an address, new address."""
    label = find(editor, "Addresses", "Text").rectangle()
    icons = [
        icon
        for icon in editor.descendants(control_type="Image")
        if abs(icon.rectangle().right - label.right) <= 5
        and label.bottom <= icon.rectangle().top < label.bottom + 80
    ]
    if len(icons) != 2:
        raise UIFailed(f"found {len(icons)} icons under Addresses, expected 2")
    return sorted(icons, key=lambda icon: icon.rectangle().top)


def grid_pane(parent: BaseWrapper) -> BaseWrapper:
    """The tallest grid under parent: UIA sees a NatTable as a pane with only scroll bars."""
    grids = [
        pane
        for pane in parent.descendants(control_type="Pane")
        if all(part.element_info.control_type in SCROLL_PARTS for part in pane.descendants())
    ]
    if not grids:
        raise UIFailed("no grid found")
    return max(grids, key=lambda pane: pane.rectangle().height())
