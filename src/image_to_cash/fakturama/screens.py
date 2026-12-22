from pathlib import Path

from pywinauto.base_wrapper import BaseWrapper

from image_to_cash.errors import UIFailed
from image_to_cash.fakturama.app import App
from image_to_cash.fakturama.controls import find, wait_until
from image_to_cash.fakturama.grids import DOCUMENTS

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
