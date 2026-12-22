from datetime import date
from decimal import Decimal
from pathlib import Path

from pywinauto import Desktop
from pywinauto.base_wrapper import BaseWrapper

from image_to_cash.errors import DuplicateContact, FollowUpExists, UIFailed
from image_to_cash.fakturama import clipboard
from image_to_cash.fakturama.app import PRODUCT_SELECTOR, SELECTOR, App
from image_to_cash.fakturama.controls import (
    ABSENCE_WAIT,
    combo_items,
    field_after_label,
    find,
    read_value,
    right_of,
    row_after_label,
    wait_until,
)
from image_to_cash.fakturama.formats import (
    MAIN_ADDRESS,
    NEW_INVOICE,
    NEW_ORDER,
    PAYMENT_TERMS,
    ROLES,
    SECOND_ADDRESS,
    STANDARD_RATE,
    currency_code,
    fakturama_date,
    fakturama_discount,
    fakturama_money,
    parse_money,
)
from image_to_cash.fakturama.grids import (
    ADDRESSES,
    DOCUMENTS,
    ITEMS,
    PAYMENTS,
    PRODUCTS,
    VATS,
    parse_row,
)
from image_to_cash.order.model import Address, Item, Order

ADDRESS_TABS = ("Invoice addr.", "Delivery addr.")
NEW_DEBTOR = "New Debtor"
NEW_PAYMENT = "New Term of Payment"
# The Data tree node of the payment methods list, and its view's tab title.
PAYMENT_LIST = "terms of payment"
# UIA names the payment code combo by its untranslated resource key.
PAYMENT_CODE = "!editorPaymentPaymentcode!"
NEW_VAT = "New TAX Rate"
NEW_PRODUCT = "New product"
# The totals under an Order's or Invoice's Items, by their field names.
TOTALS = ("Total Net", "Discount", "VAT", "Total")

# What UIA shows inside a NatTable grid: its scroll bars and nothing else.
SCROLL_PARTS = {"ScrollBar", "Button", "Thumb"}
# The icon of a Documents row tells an Order from an Invoice.
ICONS = {"Orders": "ICON_ORDER", "Invoices": "ICON_INVOICE"}


class Screens:
    """The Fakturama screens the flow uses. Each action checks its result or raises UIFailed."""

    def __init__(self, app: App) -> None:
        self.app = app
        # The fields read back since the last screenshot, boxed on it.
        self.marks: dict[str, BaseWrapper] = {}
        # The workspace's currency, once read_currency has read it; amounts are typed in it.
        self.currency = "EUR"

    def read(self, control: BaseWrapper, name: str) -> str:
        """A field's value, remembered so the next screenshot boxes it."""
        self.marks[name] = control
        return read_value(control)

    def screenshot(self, path: Path) -> None:
        """Save Fakturama's window with a box around each field read since the last one."""
        # A screen grab shows whatever is on top, so Fakturama comes to the front first. A dialog
        # that stopped the run is what the screenshot must show.
        self.app.front(check_dialogs=False)
        marks = []
        for name, control in self.marks.items():
            # A field in a closed editor or a hidden tab is not boxed.
            try:
                if control.is_visible():
                    box = control.rectangle()
                    marks.append(((box.left, box.top, box.right, box.bottom), name))
            except Exception:  # UIA raises several kinds of error for a gone element
                continue
        self.marks = {}
        self.app.screenshot(path, marks)

    def find_documents(
        self, reference: str, show: str = "Orders"
    ) -> dict[str, list[dict[str, str]]]:
        """The Orders and the Invoices whose Cust.Ref. is exactly reference.

        The list named show is read last, so it is the one on screen afterwards.
        """
        app = self.app
        view = self.open_view("Documents")
        lists = self.document_lists(view)
        found = {}
        for node in sorted(ICONS, key=lambda node: node == show):
            if node not in lists:
                found[node] = []
                continue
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
        # The search stays, so the step's screenshot shows the reference's documents.
        self.marks["Documents found"] = grid_pane(view)
        return found

    def document_lists(self, view: BaseWrapper) -> set[str]:
        """Which of the Orders and Invoices lists the Documents tree shows, once that is proven.

        Fakturama shows a list's node only once it holds a document, so a new workspace has
        neither. A node that is missing because the tree is still loading would make the bot
        start a second Order, so a missing node counts only after ABSENCE_WAIT, and only when
        the tree shows other nodes or the unfiltered Documents list is empty too.
        """

        def nodes() -> set[str]:
            return {item.window_text() for item in view.descendants(control_type="TreeItem")}

        try:
            wait_until(lambda: set(ICONS) <= nodes(), ABSENCE_WAIT, "the Orders and Invoices lists")
        except UIFailed:
            pass
        if shown := nodes():
            return shown & set(ICONS)
        # No node at all: either the workspace has no document, or the tree is not drawn yet.
        app = self.app
        app.set_text(find(view, None, "Edit"), "", commit="")
        if rows := app.read_rows(grid_pane(view), DOCUMENTS, "Document"):
            raise UIFailed(
                f"Documents lists {len(rows)} documents but its tree shows no list; "
                "cannot tell whether the order was started"
            )
        return set()

    def open_document(self, node: str, number: str) -> None:
        """Open the saved Order or Invoice number from its Documents list (Orders, Invoices)."""
        app = self.app
        view = self.open_view("Documents")
        app.click(find(view, node, "TreeItem"))
        app.set_text(find(view, None, "Edit"), number, commit="")
        pane = grid_pane(view)
        rows = app.read_rows(pane, DOCUMENTS, "Document")
        if len(found := [i for i, row in enumerate(rows) if row["Document"] == number]) != 1:
            raise UIFailed(f"{node} lists {len(found)} rows for {number}")
        # Reading the rows moved the selection to the last one.
        grid = app.grid(pane)
        app.click_at(grid.point(0, "Document"))
        app.keys("^{HOME}")
        app.click_at(grid.point(found[0], "Document"), double=True)
        app.editor(number, timeout=10)
        app.set_text(find(self.open_view("Documents"), None, "Edit"), "", commit="")

    def open_view(self, name: str) -> BaseWrapper:
        """Show a list under Data (Documents, VATs, Products, terms of payment); return its view."""
        app = self.app
        app.front()
        app.click(find(app.main(), name, "Text"))
        return wait_until(lambda: app.main().descendants(title=name, control_type="Tab"), 5, name)[
            0
        ]

    def find_vats(self, name: str) -> list[dict[str, str]]:
        """The VATs named name, each with its VAT code, which only the VAT editor shows."""
        app = self.app
        view = self.open_view("VATs")
        app.set_text(find(view, None, "Edit"), name, commit="")
        pane = grid_pane(view)
        rows = app.read_rows(pane, VATS, "Name")
        found = [row for row in rows if row["Name"] == name]
        if len(found) == 1:
            # Reading the rows moved the selection to the last one.
            app.click_at(app.grid(pane).point(0, "Name"))
            app.keys("^{HOME}")
            app.click_at(app.grid(pane).point(rows.index(found[0]), "Name"), double=True)
            editor = app.editor(name, timeout=10)
            found[0]["Code"] = read_value(find(editor, "VAT code (E-Invoice)", "ComboBox")).strip()
            self.close_editor(name)
        app.set_text(find(self.open_view("VATs"), None, "Edit"), "", commit="")
        return found

    def create_vat(self, name: str, rate: Decimal) -> None:
        """Save a VAT with Name and Description name, the rate and the Standard rate code."""
        app = self.app
        self.open_view("VATs")
        find(app.main(), "Create a new tax rate", "Button").invoke()
        editor = app.editor(NEW_VAT)
        app.set_text(find(editor, "Name", "Edit"), name)
        app.set_text(find(editor, "Description", "Edit"), name)
        app.set_text(
            find(editor, "Value", "Edit"), f"{rate.normalize():f}", f"{rate.normalize():f}%"
        )
        code = find(editor, "VAT code (E-Invoice)", "ComboBox")
        if read_value(code).strip() != STANDARD_RATE:
            app.select(code, STANDARD_RATE)
        self.close_editor(app.save(NEW_VAT))

    def find_products(self, sku: str) -> list[dict[str, str]]:
        """The products whose Item No. is exactly sku, from the Products list.

        The list is used, not the Order's product selector: the selector closes by itself and
        adds a line as soon as its search leaves one product, which may be another SKU.
        """
        app = self.app
        view = self.open_view("Products")
        app.set_text(find(view, None, "Edit"), sku, commit="")
        rows = app.read_rows(grid_pane(view), PRODUCTS, "Item No.")
        app.set_text(find(self.open_view("Products"), None, "Edit"), "", commit="")
        return [row for row in rows if row["Item No."] == sku]

    def create_product(self, sku: str, name: str, gross: Decimal, vat: str) -> None:
        """Save a product: Item No. sku, Name and Description name, the gross price, the VAT
        (by its Description), and cost price and Stock at zero (brief)."""
        app = self.app
        app.front()
        find(app.main(), "Create a new product", "Button").invoke()
        editor = app.editor(NEW_PRODUCT)
        app.set_text(find(editor, "Item Number", "Edit"), sku)
        app.set_text(find(editor, "Name", "Edit"), name)
        # Description is a multi-line field: Tab would be typed into it.
        app.set_text(find(editor, "Description", "Edit"), name, commit="^{TAB}")
        app.select(find(editor, "VAT", "ComboBox"), vat)
        # Set after the VAT: changing the VAT keeps the gross price (smoke test), but the price
        # is read back last either way.
        app.set_text(
            field_after_label(editor, "Price (gross)"),
            f"{gross}",
            fakturama_money(gross, self.currency),
        )
        # Compared as amounts: the cost price shows €0.00 at first and 0 once a price is set.
        shown = {
            "cost price (net)": read_value(field_after_label(editor, "cost price (net)")),
            "Stock": read_value(find(editor, "Stock", "Edit")),
        }
        if any(parse_money(value) != 0 for value in shown.values()):
            raise UIFailed(f"the new product shows {shown}; both must be 0")
        self.close_editor(app.save(NEW_PRODUCT))

    def new_order(self) -> str:
        """Open a New Order and return the No. Fakturama proposes."""
        self.app.front()
        find(self.app.main(), "Create: New Order", "Button").invoke()
        return read_value(field_after_label(self.app.editor(NEW_ORDER), "No."))

    def read_currency(self, title: str) -> str:
        """The workspace's currency, from the Total of the Order or Invoice named title.

        A workspace has one currency, and every money field shows its symbol, also the €0.00 of
        a New Order that nothing has been typed into yet.
        """
        editor = self.app.show(title)
        self.currency = currency_code(self.read(find(editor, "Total", "Edit"), "Total"))
        return self.currency

    def open_common_data(self, editor: BaseWrapper) -> None:
        """Open the document's "common data" section (Cust.Ref., addresses) if it is closed.

        A new workspace starts with it closed. Its title bar is a pane with no name, the one
        just above the Items table; a click on its title opens it.
        """
        if editor.descendants(title="Cust.Ref.", control_type="Edit"):
            return
        items = find(editor, "Items", "Text").rectangle()
        bars = [
            pane.rectangle()
            for pane in editor.descendants(control_type="Pane")
            if pane.rectangle().bottom <= items.top
            and pane.rectangle().height() < 40
            and pane.rectangle().width() > 500
        ]
        if not bars:
            raise UIFailed("no 'common data' title bar above the Items table")
        bar = max(bars, key=lambda bar: bar.top)
        self.app.click_at((bar.left + 40, (bar.top + bar.bottom) // 2))
        wait_until(
            lambda: editor.descendants(title="Cust.Ref.", control_type="Edit"),
            3,
            "the common data section to open",
        )

    def fill_order_header(self, order_date: date, reference: str) -> None:
        app = self.app
        editor = app.editor(NEW_ORDER)
        self.open_common_data(editor)
        # Typing into the segmented Date field scrambles it; pasting works.
        app.set_text(field_after_label(editor, "Date"), fakturama_date(order_date), paste=True)
        app.set_text(find(editor, "Cust.Ref.", "Edit"), reference)
        app.select(field_after_label(editor, "Date", "ComboBox"), "Net")

    def read_document(self, title: str) -> dict[str, str]:
        """The header of the Order or Invoice named title, and an Invoice's payment fields."""
        editor = self.app.show(title)
        self.open_common_data(editor)
        fields = {
            "No.": self.read(field_after_label(editor, "No."), "No."),
            "Date": self.read(field_after_label(editor, "Date"), "Date"),
            "Cust.Ref.": self.read(find(editor, "Cust.Ref.", "Edit"), "Cust.Ref."),
            "Price mode": self.read(
                field_after_label(editor, "Date", "ComboBox"), "Price mode"
            ).strip(),
            "VAT": self.read(find(editor, "VAT", "ComboBox"), "VAT mode").strip(),
        }
        if editor.descendants(title="Order Date", control_type="Text"):
            fields["Order Date"] = self.read(field_after_label(editor, "Order Date"), "Order Date")
        if paid := editor.descendants(title="paid", control_type="CheckBox"):
            combos = editor.descendants(control_type="ComboBox")
            fields["Payment"] = self.read(right_of(paid[0], combos), "Payment").strip()
            fields["paid"] = "yes" if paid[0].get_toggle_state() == 1 else "no"
            self.marks["paid"] = paid[0]
            # The date and the Value show only while paid is ticked.
            if fields["paid"] == "yes":
                fields["at"] = self.read(field_after_label(editor, "at"), "Paid at")
                fields["Value"] = self.read(find(editor, "Value", "Edit"), "Paid value")
        return fields

    def search_addresses(self, company: str) -> list[dict[str, str]]:
        """Open the Order's address selector, search for company, and read every row."""
        app = self.app
        before = {dialog.handle for dialog in app.dialogs()}
        # After a new Debtor is saved, its editor is in front of the Order.
        app.click(address_icons(app.show(NEW_ORDER))[0])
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

    def order_addresses(self, title: str = NEW_ORDER) -> dict[str, str]:
        """The text of an Order's or Invoice's address tabs; "" for a missing tab."""
        app = self.app
        editor = app.show(title)
        self.open_common_data(editor)
        shown = {}
        for name in ADDRESS_TABS:
            if not (tab := editor.descendants(title=name, control_type="TabItem")):
                shown[name] = ""
                continue
            app.click(tab[0])
            # UIA shows the text of an address tab only once it is selected; until then the
            # text box can still be the other tab's.
            wait_until(tab[0].is_selected, 2, f"the {name} tab")
            shown[name] = wait_until(
                lambda: self.read(self.address_box(editor), "Address"), 2, name
            )
        # Fakturama cannot save an Order or Invoice while its Delivery tab is selected: Save
        # fails with "Failed to persist contents of part".
        first = editor.descendants(title=ADDRESS_TABS[0], control_type="TabItem")
        if first and not first[0].is_selected():
            app.click(first[0])
            wait_until(first[0].is_selected, 2, f"the {ADDRESS_TABS[0]} tab")
        return shown

    @staticmethod
    def address_box(editor: BaseWrapper) -> BaseWrapper:
        return right_of(address_icons(editor)[0], editor.descendants(control_type="Edit"))

    def add_product(self, sku: str) -> None:
        """Add a line for the product through the Order's product selector."""
        app = self.app
        before = {dialog.handle for dialog in app.dialogs()}
        app.click(items_icon(app.show(NEW_ORDER)))
        selector = wait_until(
            lambda: [d for d in self.product_selectors() if d.handle not in before],
            10,
            "the product selector",
        )[0]
        search = find(selector, None, "Edit")
        app.click(search)
        wait_until(search.has_keyboard_focus, 1, "the search to take the focus")
        # The selector closes and adds the line as soon as its search leaves one product, so
        # the SKU is pasted in one go: the rest of a typed SKU would go into the Order.
        clipboard.put(sku)
        app.keys("^v")
        try:
            wait_until(lambda: not self.product_selectors(), 3, "the selector to close")
            return
        except UIFailed:
            pass
        # Other products contain the SKU, so the selector stays open: pick the exact one.
        pane = grid_pane(selector)
        rows = app.read_rows(pane, PRODUCTS, "Item No.")
        if len(found := [i for i, row in enumerate(rows) if row["Item No."] == sku]) != 1:
            raise UIFailed(f"the product selector shows {len(found)} rows with {sku}")
        app.click_at(app.grid(pane).point(0, "Item No."))
        app.keys("^{HOME}")
        app.click_at(app.grid(pane).point(found[0], "Item No."))
        if (copied := parse_row(app.copy_row(), PRODUCTS)["Item No."]) != sku:
            raise UIFailed(f"clicked {copied} instead of {sku}")
        find(selector, "OK", "Button").invoke()
        wait_until(lambda: not self.product_selectors(), 5, "the selector to close")

    def product_selectors(self) -> list[BaseWrapper]:
        return [d for d in self.app.dialogs() if d.window_text() == PRODUCT_SELECTOR]

    def set_line(self, index: int, item: Item) -> dict[str, str]:
        """Give the line at index the image's Qty, net price and discount; return the line."""
        app = self.app
        pane = items_pane(app.show(NEW_ORDER))
        row = app.edit_cell(pane, index, "Qty.", f"{item.quantity}", ITEMS)
        if row["Item No."] != item.sku:
            raise UIFailed(f"line {index + 1} is {row['Item No.']}, not {item.sku}")
        # The product's own price, unless it differs from the image.
        if parse_money(row["U.Price"]) != item.unit_net:
            row = app.edit_cell(pane, index, "U.Price", f"{item.unit_net}", ITEMS)
        if item.discount_pct:
            row = app.edit_cell(pane, index, "Discount", f"{item.discount_pct}", ITEMS)
        return row

    def create_invoice(self, order_no: str) -> None:
        """Open a New Invoice as a follow-up of the saved Order, so the two stay linked."""
        app = self.app
        editor = app.show(order_no)
        before = {dialog.handle for dialog in app.dialogs()}
        find(find(editor, "Create a follow-up document", "Group"), "Invoice", "Button").invoke()

        def opened() -> list[BaseWrapper] | bool:
            new = [d for d in app.dialogs() if d.handle not in before]
            return new or f"*{NEW_INVOICE}" in app.tabs()

        if isinstance(new := wait_until(opened, 10, "the New Invoice"), list):
            texts = [text.window_text() for text in new[0].descendants(control_type="Text")]
            if new[0].window_text() == "Warning":
                # "There's already a follow-up of this document (INV...)": No makes nothing.
                find(new[0], "No", "Button").invoke()
                raise FollowUpExists(" ".join(texts))
            raise UIFailed(f"{new[0].window_text()!r} opened: {texts}")
        app.editor(NEW_INVOICE)

    def set_paid(self, title: str, day: date, value: Decimal) -> None:
        """Tick paid on the Invoice, and set the payment date and the paid amount."""
        app = self.app
        box = find(app.show(title), "paid", "CheckBox")
        if box.get_toggle_state() != 1:
            box.toggle()
        editor = wait_until(
            lambda: (
                app.editor(title).descendants(title="Value", control_type="Edit")
                and app.editor(title)
            ),
            3,
            "the paid fields",
        )
        app.set_text(field_after_label(editor, "at"), fakturama_date(day), paste=True)
        # Ticking paid fills Value with the total; it is typed anyway and read back.
        app.set_text(
            find(editor, "Value", "Edit"), f"{value}", fakturama_money(value, self.currency)
        )

    def set_payment(self, title: str, method: str) -> None:
        """Pick the payment method in the Invoice's combo next to paid, with real keys.

        select reads the combo back; the flow reads it again after Save.
        """
        editor = self.app.show(title)
        paid = find(editor, "paid", "CheckBox")
        self.app.select(right_of(paid, editor.descendants(control_type="ComboBox")), method)

    def read_lines(self, title: str = NEW_ORDER) -> list[dict[str, str]]:
        """Every Items line of the Order or Invoice named title."""
        pane = items_pane(self.app.show(title))
        self.marks["Items"] = pane
        return self.app.read_rows(pane, ITEMS, "Pos.")

    def read_totals(self, title: str = NEW_ORDER) -> dict[str, str]:
        """The totals under the Items, and the shipping amount."""
        editor = self.app.show(title)
        totals = {name: self.read(find(editor, name, "Edit"), name) for name in TOTALS}
        shipping = find(editor, "Shipping", "ComboBox")
        amount = right_of(shipping, editor.descendants(control_type="Edit"))
        totals["Shipping"] = self.read(amount, "Shipping")
        return totals

    def set_order_discount(self, title: str, pct: Decimal) -> None:
        """Type the order discount under the Items; the field shows it negative."""
        editor = self.app.show(title)
        field = find(editor, "Discount", "Edit")
        self.app.set_text(field, f"{pct.normalize():f}", fakturama_discount(pct))

    def set_shipping(self, title: str, amount: Decimal) -> None:
        """Type the net shipping amount right of the Shipping combo.

        The combo keeps "Free of shipping costs"; the typed amount still counts and stays
        after Save (probe). A follow-up Invoice does not copy it.
        """
        editor = self.app.show(title)
        combo = find(editor, "Shipping", "ComboBox")
        field = right_of(combo, editor.descendants(control_type="Edit"))
        self.app.set_text(field, f"{amount}", fakturama_money(amount, self.currency))

    def save(self, title: str) -> str:
        """Save the Order or Invoice named title once and return its number."""
        return self.app.save(title)

    def close_editor(self, title: str) -> None:
        self.app.show(title)
        self.app.close_editor(title)

    def open_new_debtor(self) -> None:
        self.app.front()
        self.app.click(find(self.app.main(), "New Contact", "Text"))
        self.app.editor(NEW_DEBTOR)

    def debtor_payment_methods(self) -> list[str]:
        """What the New Debtor's Payment combo offers: each payment method's Description."""
        self.app.click(find(self.app.show(NEW_DEBTOR), "Miscellaneous", "TabItem"))
        return combo_items(find(self.app.editor(NEW_DEBTOR), "Payment", "ComboBox"))

    def find_payment_methods(self, name: str) -> list[dict[str, str]]:
        """The payment methods named name; one alone also gets its Code and terms, which only
        its editor shows."""
        app = self.app
        view = self.open_view(PAYMENT_LIST)
        app.set_text(find(view, None, "Edit"), name, commit="")
        pane = grid_pane(view)
        rows = app.read_rows(pane, PAYMENTS, "Name")
        found = [row for row in rows if row["Name"] == name]
        if len(found) == 1:
            # Reading the rows moved the selection to the last one.
            app.click_at(app.grid(pane).point(0, "Name"))
            app.keys("^{HOME}")
            app.click_at(app.grid(pane).point(rows.index(found[0]), "Name"), double=True)
            editor = app.editor(name, timeout=10)
            found[0]["Code"] = read_value(find(editor, PAYMENT_CODE, "ComboBox")).strip()
            found[0] |= {field: read_value(find(editor, field, "Edit")) for field in PAYMENT_TERMS}
            self.close_editor(name)
        app.set_text(find(self.open_view(PAYMENT_LIST), None, "Edit"), "", commit="")
        return found

    def create_payment_method(self, name: str, code: str) -> None:
        """Save a payment method with Name and Description name, the payment code, no terms."""
        app = self.app
        app.front()
        app.click(find(app.main(), "terms of payment", "Text"))
        wait_until(
            lambda: app.main().descendants(
                title="Create a new term of payment", control_type="Button"
            ),
            5,
            "the terms of payment list",
        )[0].invoke()
        editor = app.editor(NEW_PAYMENT)
        app.set_text(find(editor, "Name", "Edit"), name)
        app.set_text(find(editor, "Description", "Edit"), name)
        app.select(find(editor, PAYMENT_CODE, "ComboBox"), code)
        terms = {field: read_value(find(editor, field, "Edit")) for field in PAYMENT_TERMS}
        if terms != PAYMENT_TERMS:
            raise UIFailed(f"the new payment method has the terms {terms}")
        self.close_editor(app.save(NEW_PAYMENT))

    def fill_debtor(self, order: Order) -> None:
        """Type the image's customer into the New Debtor: one address, or two with their roles.

        Fakturama's "Duplicate Contact" warning stops the typing; it is left open for a person.
        """
        try:
            self.type_debtor(order)
        except UIFailed:
            self.raise_duplicate_contact()
            raise
        self.raise_duplicate_contact()

    def raise_duplicate_contact(self) -> None:
        for dialog in self.app.dialogs():
            if dialog.window_text() == "Duplicate Contact":
                texts = [text.window_text() for text in dialog.descendants(control_type="Text")]
                message = " ".join(" ".join(texts).split())
                raise DuplicateContact(message or "Fakturama opened 'Duplicate Contact'")

    def type_debtor(self, order: Order) -> None:
        app = self.app
        app.click(find(app.show(NEW_DEBTOR), "Addresses", "TabItem"))
        editor = app.editor(NEW_DEBTOR)
        # Company is a multi-line field: Tab would be typed into it.
        app.set_text(find(editor, "Company", "Edit"), order.company, commit="^{TAB}")
        first, last = row_after_label(editor, "First Name Last Name", 2)
        app.set_text(first, order.first_name)
        app.set_text(last, order.last_name)
        one_address = order.delivery == order.billing
        self.fill_address(
            MAIN_ADDRESS, order.billing, order.company, ROLES[: 2 if one_address else 1]
        )
        app.set_text(find(self.address_tab(MAIN_ADDRESS), "E-Mail", "Edit"), order.email)
        app.set_text(find(self.address_tab(MAIN_ADDRESS), "Telephone", "Edit"), order.phone)
        if not one_address:
            find(app.editor(NEW_DEBTOR), "+", "Button").invoke()
            wait_until(
                lambda: self.address_tabs(NEW_DEBTOR) == [MAIN_ADDRESS, SECOND_ADDRESS], 3, "+"
            )
            self.fill_address(SECOND_ADDRESS, order.delivery, order.company, ROLES[1:])
        app.click(find(app.editor(NEW_DEBTOR), "Miscellaneous", "TabItem"))
        editor = app.editor(NEW_DEBTOR)
        app.set_text(find(editor, "Alias name", "Edit"), order.alias)
        app.select(find(editor, "Payment", "ComboBox"), order.payment_method)
        app.select(find(editor, "Net or Gross", "ComboBox"), "Net")

    def fill_address(
        self, name: str, address: Address, company: str, roles: tuple[str, ...]
    ) -> None:
        app = self.app
        app.click(find(app.editor(NEW_DEBTOR), name, "TabItem"))
        tab = self.address_tab(name)
        if address.name != company:
            app.set_text(find(tab, "additional name", "Edit"), address.name)
        app.set_text(find(tab, "Street", "Edit"), address.street)
        zip_code, city = row_after_label(tab, "ZIP - City", 2)
        app.set_text(zip_code, address.zip)
        app.set_text(city, address.city)
        app.select(find(tab, "Country", "ComboBox"), address.country)
        self.set_roles(name, roles)

    def set_roles(self, name: str, roles: tuple[str, ...]) -> None:
        """Tick exactly these roles in the address type popup of one address tab."""
        tab = self.address_tab(name)
        label = find(tab, "address type", "Text").rectangle()
        buttons = [
            button
            for button in tab.descendants(control_type="Button")
            if not button.window_text() and abs(button.rectangle().top - label.top) < 8
        ]
        if len(buttons) != 1:
            raise UIFailed(f"{len(buttons)} address type buttons in {name!r}")
        below = buttons[0].rectangle().bottom
        buttons[0].invoke()

        # Old popups stay in UIA, and toggling their boxes changes another address without a
        # word (smoke test). Only the boxes just under this button belong to its popup.
        def boxes() -> list[BaseWrapper]:
            found = [
                box
                for window in Desktop(backend="uia").windows(process=self.app.pid)
                for box in window.descendants(control_type="CheckBox")
                if box.window_text() in ROLES and 0 <= box.rectangle().top - below < 40
            ]
            return found if len(found) == len(ROLES) else []

        for box in wait_until(boxes, 3, "the address type popup"):
            if (box.get_toggle_state() == 1) != (box.window_text() in roles):
                box.toggle()
        # Enter would answer the warning if one opened in the meantime.
        self.raise_duplicate_contact()
        self.app.keys("{ENTER}")
        wait_until(
            lambda: self.address_role(self.address_tab(name)) == ",".join(roles),
            2,
            f"{name!r} to show the roles {roles}",
        )

    def address_tab(self, name: str, title: str = NEW_DEBTOR) -> BaseWrapper:
        return find(self.app.editor(title), name, "Tab")

    def address_tabs(self, title: str) -> list[str]:
        names = (MAIN_ADDRESS, SECOND_ADDRESS)
        tabs = self.app.editor(title).descendants(control_type="TabItem")
        return [tab.window_text() for tab in tabs if tab.window_text() in names]

    @staticmethod
    def address_role(tab: BaseWrapper) -> str:
        return read_value(row_after_label(tab, "address type", 1)[0])

    def read_debtor(self, title: str = NEW_DEBTOR) -> dict[str, str]:
        """Every field fill_debtor types, as the Debtor editor named title shows it."""
        app = self.app
        app.click(find(app.show(title), "Addresses", "TabItem"))
        editor = app.editor(title)
        first, last = row_after_label(editor, "First Name Last Name", 2)
        fields = {
            "Company": read_value(find(editor, "Company", "Edit")),
            "First Name": read_value(first),
            "Last Name": read_value(last),
        }
        for name in self.address_tabs(title):
            app.click(find(app.editor(title), name, "TabItem"))
            tab = self.address_tab(name, title)
            zip_code, city = row_after_label(tab, "ZIP - City", 2)
            shown = {
                "additional name": read_value(find(tab, "additional name", "Edit")),
                "Street": read_value(find(tab, "Street", "Edit")),
                "ZIP": read_value(zip_code),
                "City": read_value(city),
                "Country": read_value(find(tab, "Country", "ComboBox")).strip(),
                "address type": self.address_role(tab),
            }
            if name == MAIN_ADDRESS:
                shown["E-Mail"] = read_value(find(tab, "E-Mail", "Edit"))
                shown["Telephone"] = read_value(find(tab, "Telephone", "Edit"))
            fields |= {f"{name}: {field}": value for field, value in shown.items()}
        app.click(find(app.editor(title), "Miscellaneous", "TabItem"))
        editor = app.editor(title)
        for field in ("Alias name", "Discount"):
            fields[field] = read_value(find(editor, field, "Edit"))
        for field in ("Payment", "Net or Gross"):
            fields[field] = read_value(find(editor, field, "ComboBox")).strip()
        return fields

    def save_debtor(self) -> str:
        """Save the New Debtor once and return its new title."""
        try:
            return self.app.save(NEW_DEBTOR)
        except UIFailed:
            # The warning can also open on Save; it is the reason, not "no sign of a save".
            self.raise_duplicate_contact()
            raise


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


def items_icon(editor: BaseWrapper) -> BaseWrapper:
    """The unnamed icon just under the Items label: it opens the product selector."""
    label = find(editor, "Items", "Text").rectangle()
    icons = [
        icon
        for icon in editor.descendants(control_type="Image")
        if abs(icon.rectangle().right - label.right) <= 5
        and label.bottom <= icon.rectangle().top < label.bottom + 20
    ]
    if len(icons) != 1:
        raise UIFailed(f"found {len(icons)} icons under Items, expected 1")
    return icons[0]


def items_pane(editor: BaseWrapper) -> BaseWrapper:
    """The Items grid: the innermost pane right of the Items label.

    Unlike other grids it holds a cell editor, so grid_pane's scroll-bars rule does not fit.
    """
    label = find(editor, "Items", "Text").rectangle()
    x, y = label.right + 20, (label.top + label.bottom) // 2
    panes = [
        pane
        for pane in editor.descendants(control_type="Pane")
        if (box := pane.rectangle()).left <= x <= box.right
        and box.top <= y <= box.bottom
        and not pane.children(control_type="Pane")
    ]
    if len(panes) != 1:
        raise UIFailed(f"found {len(panes)} Items grids")
    return panes[0]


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
