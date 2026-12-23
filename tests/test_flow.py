from decimal import Decimal

import pytest

from image_to_cash.compare import EMAIL, debtor_fields
from image_to_cash.errors import (
    DuplicateContact,
    FollowUpExists,
    ManualReview,
    NotOffered,
    NumberFormat,
    StepFailed,
    UIFailed,
)
from image_to_cash.flow import Existing, Flow, Result

NORTHSTAR = {
    "No.": "CUST000001",
    "First Name": "Marta",
    "Name": "Klein",
    "Company": "Northstar Office GmbH",
    "ZIP": "10117",
    "City": "Berlin",
    "Roles": "BILLING",
    "Extra 1": "",
    "Extra 2": "",
}
OTHER = NORTHSTAR | {"No.": "CUST000002", "Company": "Acme AG"}

# The sample's delivery block names a warehouse; the Order and Invoice show the company.
LOST_DELIVERY = (
    "the image's delivery name 'Northstar Office Warehouse' is not on the Order or Invoice: "
    "they show the company 'Northstar Office GmbH'"
)


def copied_line(item):
    """An Items line as Fakturama copies it, made from the image's line."""
    return {
        "Qty.": f"{item.quantity:.2f}",
        "Item No.": item.sku,
        "Name": item.description,
        "VAT": copied_vat(f"{item.vat_pct / 100}"),
        "U.Price": f"EUR {item.unit_net.normalize():f}",
        "Discount": f"{-item.discount_pct / 100}",
        "Price": f"EUR {item.line_net.normalize():f}",
    }


def copied_vat(rate, code="S", name="VAT 19%"):
    """A VAT as a copied product or Items row holds it."""
    return f"VAT taxValue: [{rate}] code: [{code}] description: [{name}] name: [{name}]"


TOTALS = {
    "Total Net": "€570.00",
    "Discount": "0%",
    "Shipping": "€0.00",
    "VAT": "€108.30",
    "Total": "€678.30",
}


# A New Invoice that copied the sample Order faithfully, before paid is ticked.
INVOICE = {
    "No.": "INV000007",
    "Date": "Dec 22, 2026",
    "Cust.Ref.": "WEB-2026-0714-A17",
    "Order Date": "Jul 14, 2026",
    "Price mode": "Net",
    "VAT": "With VAT",
    "Payment": "Bank Transfer",
    "paid": "no",
}


def document_row(number, reference):
    """A Documents row of the sample order as find_documents returns it."""
    return {
        "Icon": "ICON_ORDER" if number.startswith("PO") else "ICON_INVOICE",
        "Document": number,
        "Date": "Tue Jul 14 00:00:00 EEST 2026",
        "Cust.Ref.": reference,
        "State": "COMMAND_ORDER_PENDING" if number.startswith("PO") else "COMMAND_CHECKED",
        "Total": "678.3",
    }


# The image's payment method as the bot creates it, with its editor's code and terms.
BANK_TRANSFER = {
    "Standard": "false",
    "Name": "Bank Transfer",
    "Description": "Bank Transfer",
    "Code": "Credit transfer",
    "Cash discount": "0%",
    "Discount Days": "0",
    "Net Days": "0",
}


def tab_text(address):
    """An Order address tab as Fakturama shows it."""
    lines = [
        "Northstar Office GmbH",
        "Marta Klein",
        address.street,
        f"{address.zip} {address.city}",
    ]
    return "\r\n".join(lines)


class FakeScreens:
    """Stands in for fakturama.screens.Screens: scripted answers, and a log of every call."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.screenshot_fails = False
        self.shots = []  # the file names of the screenshots taken
        self.documents = {"Orders": [], "Invoices": []}
        self.header = {}
        self.searches = []  # rows of the address selector, one list per search
        self.addresses = {}
        self.payment_methods = [BANK_TRANSFER]  # what the terms of payment list shows
        self.methods = []  # what the Payment combo offers, one list per New Debtor
        self.debtor = {}  # what the Debtor editor shows
        self.saved_debtor = None  # what it shows after Save; None: the same
        self.duplicate = False
        self.duplicate_on_save = False
        self.vats = []  # what the VATs list shows for a name, one list per search
        self.products = []  # what the Products list shows for a SKU, one list per search
        self.lines = []  # the Items lines, as copied
        self.line_changes = {}  # a line's index: what set_line shows other than the image
        self.totals = {}
        self.rows = {}  # a document's number: what its Documents row shows other than usual
        self.editors = {}  # an open Order or Invoice editor's title: its header and payment
        self.invoice = {}  # what a New Invoice shows other than a faithful copy
        self.follow_up_exists = False
        self.payments = ["Bank Transfer", "Pay Cash"]  # what the Invoice's Payment combo offers
        self.after_save = {}  # what a saved Invoice shows other than before Save
        self.crash_after_save = None  # a title whose Save works but is never confirmed
        self.save_fails = False
        self.currency = "EUR"  # what every document's Total shows

    def screenshot(self, path):
        self.shots.append(path.name)
        if self.screenshot_fails:
            raise UIFailed("cannot find the Fakturama window")
        path.write_bytes(b"png")

    def new_order(self):
        self.calls.append("new_order")
        self.header = {"No.": "PO000012", "Price mode": "Gross", "VAT": "With VAT"}
        return "PO000012"

    def fill_order_header(self, order_date, reference):
        self.calls.append("fill_order_header")
        self.header |= {"Date": f"{order_date:%b} {order_date.day}, {order_date.year}"}
        self.header |= {"Cust.Ref.": reference, "Price mode": "Net"}

    def read_document(self, title):
        return dict(self.header if title == "New Order" else self.editors[title])

    def search_addresses(self, company):
        self.calls.append(f"search_addresses {company}")
        return self.searches.pop(0)

    def pick_address(self, index, row):
        self.calls.append(f"pick_address {index} {row['No.']}")

    def order_addresses(self, title):
        self.calls.append(f"order_addresses {title}")
        return self.addresses

    def cancel_selector(self):
        self.calls.append("cancel_selector")

    def open_new_debtor(self):
        self.calls.append("open_new_debtor")

    def debtor_payment_methods(self):
        return self.methods.pop(0)

    def find_payment_methods(self, name):
        self.calls.append(f"find_payment_methods {name}")
        return [dict(row) for row in self.payment_methods]

    def create_payment_method(self, name, code):
        self.calls.append(f"create_payment_method {name} {code}")

    def fill_debtor(self, order):
        self.calls.append("fill_debtor")
        if self.duplicate:
            raise DuplicateContact("There is already a contact with the same name and street")

    def read_debtor(self, title="New Debtor"):
        if title != "New Debtor" and self.saved_debtor is not None:
            return dict(self.saved_debtor)
        return dict(self.debtor)

    def save_debtor(self):
        self.calls.append("save_debtor")
        if self.duplicate_on_save:
            raise DuplicateContact("There is already a contact with the same name and street")
        return "Northstar Office GmbH"

    def close_editor(self, title):
        self.calls.append(f"close_editor {title}")

    def find_vats(self, name):
        self.calls.append(f"find_vats {name}")
        return [dict(row) for row in self.vats.pop(0)]

    def create_vat(self, name, rate):
        self.calls.append(f"create_vat {name} {rate}")

    def find_products(self, sku):
        self.calls.append(f"find_products {sku}")
        return [dict(row) for row in self.products.pop(0)]

    def create_product(self, sku, name, gross, vat):
        self.calls.append(f"create_product {sku} {name} {gross} {vat}")

    def add_product(self, sku):
        self.calls.append(f"add_product {sku}")

    def set_line(self, index, item):
        self.calls.append(f"set_line {index} {item.sku}")
        line = copied_line(item) | self.line_changes.get(index, {})
        self.lines.append(line)
        return dict(line)

    def read_lines(self, title):
        return [dict(line) for line in self.lines]

    def read_totals(self, title):
        return dict(self.totals)

    def read_currency(self, title):
        self.calls.append(f"read_currency {title}")
        return self.currency

    def find_documents(self, reference, show="Orders"):
        self.calls.append(f"find_documents {reference}")
        self.shown = show
        return {
            node: [
                document_row(number, reference) | self.rows.get(number, {}) for number in numbers
            ]
            for node, numbers in self.documents.items()
        }

    def create_invoice(self, order_no):
        self.calls.append(f"create_invoice {order_no}")
        if self.follow_up_exists:
            raise FollowUpExists("There's already a follow-up of this document (INV000004).")
        self.editors["New Invoice"] = INVOICE | self.invoice

    def set_paid(self, title, day, value):
        self.calls.append(f"set_paid {title} {day} {value}")
        self.editors[title] |= {"paid": "yes", "at": f"{day:%b} {day.day}, {day.year}"}
        self.editors[title] |= {"Value": f"€{value:,.2f}"}

    def set_payment(self, title, method):
        self.calls.append(f"set_payment {title} {method}")
        if (count := self.payments.count(method)) != 1:
            raise NotOffered(f"{count} items {method!r} in the list {self.payments}")
        self.editors[title]["Payment"] = method

    def open_document(self, node, number):
        self.calls.append(f"open_document {node} {number}")

    def set_order_discount(self, title, pct):
        self.calls.append(f"set_order_discount {title} {pct}")
        self.totals["Discount"] = f"-{pct}%"

    def set_shipping(self, title, amount):
        self.calls.append(f"set_shipping {title} {amount}")
        self.totals["Shipping"] = f"€{amount}"

    def save(self, title):
        self.calls.append(f"save {title}")
        if self.save_fails:
            raise UIFailed(f"no sign that {title!r} saved")
        if title == self.crash_after_save:
            # Saved, but the run stops before it can see the save.
            self.crash_after_save = None
            self.documents["Orders"].append("PO000012")
            self.editors["PO000012"] = dict(self.header)
            raise UIFailed("Fakturama stopped answering")
        node, number = {
            "New Order": ("Orders", "PO000012"),
            "New Invoice": ("Invoices", "INV000007"),
        }[title]
        self.documents[node].append(number)
        if title == "New Order":
            self.editors[number] = dict(self.header)
        if title in self.editors:
            self.editors[number] = self.editors.pop(title) | self.after_save
        return number


@pytest.fixture
def screens(order):
    screens = FakeScreens()
    screens.addresses = {
        "Invoice addr.": tab_text(order.billing),
        "Delivery addr.": tab_text(order.delivery),
    }
    return screens


@pytest.fixture
def creating(screens, order):
    """No Debtor yet; after it is saved, the selector finds it."""
    screens.searches = [[OTHER], [OTHER, NORTHSTAR]]
    screens.methods = [["Pay Cash", "Bank Transfer"]]
    screens.debtor = debtor_fields(order)
    return screens


@pytest.fixture
def flow(screens, order, tmp_path):
    return Flow(screens, order, tmp_path / "run")


def test_a_step_that_works_ends_with_its_screenshot(flow, screens):
    with flow.step("Order header"):
        pass

    assert screens.shots == ["01-order-header.png"]


def test_a_ui_failure_becomes_a_step_failure_with_a_screenshot(flow, tmp_path):
    with pytest.raises(StepFailed, match=r"\[Order header\] Save is missing"):
        with flow.step("Order header"):
            raise UIFailed("Save is missing")

    assert (tmp_path / "run" / "01-order-header.png").read_bytes() == b"png"


def test_a_review_stop_keeps_its_kind_and_gets_a_screenshot(flow, screens):
    with pytest.raises(ManualReview):
        with flow.step("Debtor"):
            raise ManualReview("Debtor", "2 exact matches")

    assert screens.shots == ["01-debtor.png"]


def test_a_failed_screenshot_is_a_warning_and_the_stop_is_kept(flow, screens):
    screens.screenshot_fails = True

    with pytest.raises(StepFailed, match="Save is missing"):
        with flow.step("Order header"):
            raise UIFailed("Save is missing")

    assert flow.warnings == [
        "no screenshot of Order header: UIFailed('cannot find the Fakturama window')"
    ]


def test_no_document_means_a_fresh_start(flow):
    assert flow.check_documents() is Existing.FRESH
    assert flow.order_no is None


def test_an_order_without_invoice_is_resumed(flow, screens):
    screens.documents["Orders"] = ["PO000001"]

    assert flow.check_documents() is Existing.ORDER_ONLY
    assert flow.order_no == "PO000001"


def test_an_order_with_its_invoice_is_done(flow, screens):
    screens.documents = {"Orders": ["PO000001"], "Invoices": ["INV000001"]}

    assert flow.check_documents() is Existing.DONE
    assert (flow.order_no, flow.invoice_no) == ("PO000001", "INV000001")


@pytest.mark.parametrize(
    "documents",
    [
        {"Orders": ["PO000001", "PO000002"], "Invoices": []},
        {"Orders": ["PO000001"], "Invoices": ["INV000001", "INV000002"]},
        {"Orders": [], "Invoices": ["INV000001"]},
    ],
)
def test_more_documents_than_one_run_makes_stop_for_review(flow, screens, documents):
    screens.documents = documents

    with pytest.raises(ManualReview, match="WEB-2026-0714-A17 has Orders"):
        flow.check_documents()
    assert screens.shots == ["01-documents-check.png"]


def test_the_header_keeps_the_proposed_number(flow, screens):
    assert flow.order_header() == "PO000012"
    assert screens.header["Date"] == "Jul 14, 2026"


def test_a_workspace_in_another_currency_stops_before_the_header_is_typed(flow, screens):
    screens.currency = "USD"

    with pytest.raises(ManualReview, match="image is in EUR, the Fakturama workspace in USD"):
        flow.order_header()
    assert screens.calls == ["new_order", "read_currency New Order", "close_editor New Order"]


def test_another_number_format_stops_for_review_and_names_the_setting(flow, screens):
    def german(title):
        screens.calls.append(f"read_currency {title}")
        raise NumberFormat("Fakturama shows amounts as '0,00 €', not as €1,234.50")

    screens.read_currency = german

    with pytest.raises(ManualReview, match="'0,00 €'.*Currency locale .* Ireland for EUR"):
        flow.order_header()
    assert screens.calls == ["new_order", "read_currency New Order", "close_editor New Order"]


def test_a_new_order_that_cannot_close_is_a_warning_and_the_review_stays(flow, screens):
    screens.currency = "USD"

    def cannot_close(title):
        raise UIFailed("'New Order' has unsaved changes")

    screens.close_editor = cannot_close

    with pytest.raises(ManualReview, match="workspace in USD"):
        flow.order_header()
    assert flow.warnings == ["the New Order stays open: 'New Order' has unsaved changes"]


def test_the_image_currency_is_the_workspaces_not_always_eur(flow, screens, order):
    order.currency = screens.currency = "USD"

    assert flow.order_header() == "PO000012"


def test_a_header_field_that_did_not_take_the_value_stops(flow, screens):
    screens.fill_order_header = lambda order_date, reference: None

    with pytest.raises(StepFailed, match="'Price mode': 'Gross'"):
        flow.order_header()


def test_one_exact_debtor_is_selected_and_its_addresses_checked(flow, screens):
    screens.searches = [[OTHER, NORTHSTAR]]

    flow.debtor()

    assert screens.calls == [
        "search_addresses Northstar Office GmbH",
        "pick_address 1 CUST000001",
        "order_addresses New Order",
    ]


@pytest.mark.parametrize(
    ("rows", "reason"),
    [
        ([NORTHSTAR, NORTHSTAR | {"No.": "CUST000009"}], "2 exact matches"),
        ([NORTHSTAR | {"ZIP": "10119"}], "exists with different details"),
    ],
)
def test_an_ambiguous_debtor_stops_before_any_pick(flow, screens, rows, reason):
    screens.searches = [rows]

    with pytest.raises(ManualReview, match=reason):
        flow.debtor()
    assert not any(call.startswith("pick_address") for call in screens.calls)


def test_a_delivery_name_the_order_cannot_show_is_a_warning(flow, screens):
    screens.searches = [[NORTHSTAR]]

    flow.debtor()
    # The Invoice's addresses are checked too; the report still lists the name once.
    flow.check_addresses("New Invoice", "Invoice", StepFailed)

    assert flow.warnings == [LOST_DELIVERY]


def test_address_names_that_are_the_company_give_no_warning(flow, screens, order):
    delivery = order.delivery.model_copy(update={"name": order.company})
    flow.order = order.model_copy(update={"delivery": delivery})
    screens.searches = [[NORTHSTAR]]

    flow.debtor()

    assert flow.warnings == []


def test_a_debtor_with_another_delivery_address_stops_for_review(flow, screens, order):
    screens.searches = [[NORTHSTAR]]
    screens.addresses["Delivery addr."] = tab_text(order.billing)

    with pytest.raises(ManualReview, match="addresses differ from the image.*Delivery addr."):
        flow.debtor()


def test_a_missing_debtor_is_created_saved_once_and_selected_again(flow, creating):
    flow.debtor()

    assert creating.calls == [
        "search_addresses Northstar Office GmbH",
        "cancel_selector",
        "find_payment_methods Bank Transfer",
        "open_new_debtor",
        "fill_debtor",
        "save_debtor",
        "close_editor Northstar Office GmbH",
        "search_addresses Northstar Office GmbH",
        "pick_address 1 CUST000001",
        "order_addresses New Order",
    ]


def test_a_payment_method_like_the_bots_is_reused(flow, creating):
    flow.debtor()

    assert "create_payment_method" not in " ".join(creating.calls)
    assert "fill_debtor" in creating.calls


def test_a_missing_payment_method_is_created_before_the_debtor_editor_opens(flow, creating):
    creating.payment_methods = []

    flow.debtor()

    assert creating.calls[2:6] == [
        "find_payment_methods Bank Transfer",
        "create_payment_method Bank Transfer Credit transfer",
        "open_new_debtor",
        "fill_debtor",
    ]


@pytest.mark.parametrize(
    "change",
    [
        {"Code": "Cash"},
        {"Net Days": "14"},
        {"Cash discount": "2%"},
        {"Description": "Bank transfer, 14 days"},
    ],
)
def test_a_payment_method_unlike_the_bots_stops_for_review(flow, creating, change):
    creating.payment_methods = [BANK_TRANSFER | change]

    with pytest.raises(ManualReview, match=f"'Bank Transfer' shows {change}"):
        flow.debtor()
    assert "open_new_debtor" not in creating.calls
    assert "create_payment_method" not in " ".join(creating.calls)


def test_two_payment_methods_with_the_images_name_stop_for_review(flow, creating):
    creating.payment_methods = [BANK_TRANSFER, BANK_TRANSFER | {"Standard": "true"}]

    with pytest.raises(ManualReview, match="2 payment methods are named 'Bank Transfer'"):
        flow.debtor()
    assert "open_new_debtor" not in creating.calls


def test_two_methods_offered_with_the_images_description_stop_for_review(flow, creating):
    creating.methods = [["Bank Transfer", "Pay Cash", "Bank Transfer"]]

    with pytest.raises(ManualReview, match="2 payment methods are 'Bank Transfer'"):
        flow.debtor()
    assert "fill_debtor" not in creating.calls


def test_a_payment_method_not_offered_stops(flow, creating):
    creating.methods = [["Pay Cash"]]

    with pytest.raises(StepFailed, match="'Bank Transfer' exists but is not offered"):
        flow.debtor()
    assert "fill_debtor" not in creating.calls


def test_fakturamas_duplicate_warning_stops_for_review_before_save(flow, creating):
    creating.duplicate = True

    with pytest.raises(ManualReview, match="Fakturama warns: There is already a contact"):
        flow.debtor()
    assert "save_debtor" not in creating.calls


def test_a_field_that_did_not_take_its_value_stops_before_save(flow, creating):
    creating.debtor["Net or Gross"] = "---"

    with pytest.raises(StepFailed, match="'Net or Gross': '---'.* before Save"):
        flow.debtor()
    assert "save_debtor" not in creating.calls


def test_a_dropped_email_is_a_warning(flow, creating, order):
    creating.saved_debtor = debtor_fields(order) | {EMAIL: ""}

    flow.debtor()

    assert flow.warnings == [
        "Fakturama dropped the e-mail 'marta.klein@example.test' on Save",
        LOST_DELIVERY,
    ]


def test_any_other_change_on_save_stops(flow, creating, order):
    creating.saved_debtor = debtor_fields(order) | {"Payment": ""}

    with pytest.raises(StepFailed, match="'Payment': ''.* after Save"):
        flow.debtor()


def test_a_saved_debtor_the_selector_does_not_find_stops(flow, creating):
    creating.searches = [[OTHER], [OTHER]]

    with pytest.raises(StepFailed, match="saved Debtor is not in the address selector"):
        flow.debtor()


def test_wrong_addresses_on_a_new_debtor_are_a_failure_not_a_review(flow, creating, order):
    creating.addresses["Delivery addr."] = tab_text(order.billing)

    with pytest.raises(StepFailed, match="addresses differ from the image"):
        flow.debtor()


def test_fakturamas_duplicate_warning_on_save_also_stops_for_review(flow, creating):
    creating.duplicate_on_save = True

    with pytest.raises(ManualReview, match="Fakturama warns: There is already a contact"):
        flow.debtor()


VAT_19 = {
    "Standard": "false",
    "Name": "VAT 19%",
    "Description": "VAT 19%",
    "Value": "0.19",
    "Code": "S (Standard rate)",
}


def test_an_existing_vat_is_reused(flow, screens):
    screens.vats = [[VAT_19]]

    assert flow.vat(Decimal("19")) == "VAT 19%"
    assert screens.calls == ["find_vats VAT 19%"]


def test_a_missing_vat_is_created_and_found_again(flow, screens):
    screens.vats = [[], [VAT_19]]

    assert flow.vat(Decimal("19")) == "VAT 19%"
    assert screens.calls == ["find_vats VAT 19%", "create_vat VAT 19% 19", "find_vats VAT 19%"]


@pytest.mark.parametrize(
    "shown",
    [
        [VAT_19, VAT_19],
        [VAT_19 | {"Value": "0.07"}],
        [VAT_19 | {"Code": "E (Exempt from tax)"}],
    ],
)
def test_an_existing_vat_that_differs_stops_for_review(flow, screens, shown):
    screens.vats = [shown]

    with pytest.raises(ManualReview):
        flow.vat(Decimal("19"))
    assert screens.shots == ["01-vat.png"]


def test_a_saved_vat_that_is_not_listed_stops_for_review(flow, screens):
    screens.vats = [[], []]

    with pytest.raises(ManualReview, match="not in the VATs list"):
        flow.vat(Decimal("19"))


CHAIR = {
    "Item No.": "CHR-ERG-01",
    "Name": "Ergonomic Desk Chair",
    "Description": "Ergonomic Desk Chair",
    "Stock": "",
    "Price": "297.5",
    "VAT": copied_vat("0.19"),
}


def test_an_existing_product_is_reused(flow, screens, order):
    screens.products = [[CHAIR]]

    flow.product(order.items[0])

    assert screens.calls == ["find_products CHR-ERG-01"]
    assert flow.warnings == []


def test_a_product_with_another_price_is_reused_with_a_warning(flow, screens, order):
    screens.products = [[CHAIR | {"Price": "300.0"}]]

    flow.product(order.items[0])

    assert flow.warnings == [
        "CHR-ERG-01 costs 300.00 gross in Fakturama, not 297.50; the line gets the image's net "
        "price 250.00"
    ]


def test_a_product_with_another_name_is_reused_with_a_warning(flow, screens, order):
    screens.products = [[CHAIR | {"Name": "Office Chair"}]]

    flow.product(order.items[0])

    assert flow.warnings == [
        "product CHR-ERG-01 is reused with the name 'Office Chair'; the image says "
        "'Ergonomic Desk Chair'"
    ]


@pytest.mark.parametrize(
    "shown",
    [
        [CHAIR, CHAIR],
        [CHAIR | {"VAT": copied_vat("0.0", "E", "Tax-free")}],
        [CHAIR | {"VAT": copied_vat("0.19", "E")}],
    ],
)
def test_a_product_with_another_vat_or_twice_stops_for_review(flow, screens, order, shown):
    screens.products = [shown]

    with pytest.raises(ManualReview):
        flow.product(order.items[0])
    assert "create_product" not in " ".join(screens.calls)


def test_a_missing_product_gets_its_vat_first_and_is_found_again(flow, screens, order):
    screens.products = [[], [CHAIR]]
    screens.vats = [[VAT_19]]

    flow.product(order.items[0])

    assert screens.calls == [
        "find_products CHR-ERG-01",
        "find_vats VAT 19%",
        "create_product CHR-ERG-01 Ergonomic Desk Chair 297.50 VAT 19%",
        "find_products CHR-ERG-01",
    ]


def test_a_saved_product_that_is_wrong_fails(flow, screens, order):
    screens.products = [[], [CHAIR | {"Price": "297.0"}]]
    screens.vats = [[VAT_19]]

    with pytest.raises(StepFailed, match="the saved product has the price 297.0"):
        flow.product(order.items[0])


def test_a_saved_product_that_is_not_listed_stops_for_review(flow, screens, order):
    screens.products = [[], []]
    screens.vats = [[VAT_19]]

    with pytest.raises(ManualReview, match="not in the Products list"):
        flow.product(order.items[0])


@pytest.fixture
def stocked(screens, order):
    """Both products exist with the image's VAT and price; the totals match the image."""
    mat = {"Item No.": "MAT-DESK-02", "Name": "Anti-Fatigue Desk Mat", "Price": "47.6"}
    screens.products = [[CHAIR], [CHAIR | mat]]
    screens.totals = dict(TOTALS)
    return screens


def test_lines_are_added_in_order_and_checked(flow, stocked):
    flow.lines()

    assert stocked.calls == [
        "find_products CHR-ERG-01",
        "add_product CHR-ERG-01",
        "set_line 0 CHR-ERG-01",
        "find_products MAT-DESK-02",
        "add_product MAT-DESK-02",
        "set_line 1 MAT-DESK-02",
    ]


@pytest.mark.parametrize(
    ("change", "shown"),
    [
        ({"Item No.": "CHR-ERG-02"}, "'Item No.': 'CHR-ERG-02'"),
        ({"Discount": "0.0"}, "'Discount': Decimal('0.0')"),
        ({"Price": "EUR 500"}, "'Price': Decimal('500.00')"),
        ({"VAT": copied_vat("0.0", "E", "Tax-free")}, "'VAT': Decimal('0.0')"),
    ],
)
def test_a_line_that_differs_from_the_image_fails(flow, stocked, change, shown):
    stocked.line_changes = {0: change}

    with pytest.raises(StepFailed, match="Line 1") as stop:
        flow.lines()
    assert shown in str(stop.value)
    assert "add_product MAT-DESK-02" not in stocked.calls


def test_wrong_totals_fail(flow, stocked):
    stocked.totals["Shipping"] = "€4.90"

    with pytest.raises(StepFailed, match=r"\[Order totals\] the totals show"):
        flow.lines()


def test_an_extra_line_fails(flow, stocked, order):
    stocked.lines = [copied_line(order.items[1])]

    with pytest.raises(StepFailed, match="3 lines, the image has 2"):
        flow.lines()


def test_the_order_is_saved_once_and_listed(flow, screens):
    flow.proposed_no = "PO000012"

    flow.save_order()

    assert screens.calls == ["save New Order", "find_documents WEB-2026-0714-A17"]
    assert flow.order_no == "PO000012"
    assert screens.shown == "Orders"


def test_an_order_saved_under_another_number_fails(flow, screens):
    flow.proposed_no = "PO000011"

    with pytest.raises(StepFailed, match="saved as PO000012, not PO000011"):
        flow.save_order()
    assert flow.order_no is None


def test_no_sign_of_a_save_fails_without_a_second_save(flow, screens):
    flow.proposed_no = "PO000012"
    screens.save_fails = True

    with pytest.raises(StepFailed, match="no sign"):
        flow.save_order()
    assert screens.calls.count("save New Order") == 1


@pytest.mark.parametrize(
    ("documents", "row", "message"),
    [
        ({"Orders": ["PO000003"]}, {}, "Documents lists"),
        ({}, {"Total": "450.0"}, "the total 450.0"),
        ({}, {"Date": "Wed Dec 23 00:00:00 EET 2026"}, "the date"),
        ({}, {"State": "COMMAND_ORDER_CLOSED"}, "the state"),
    ],
)
def test_a_saved_order_listed_wrong_fails(flow, screens, documents, row, message):
    flow.proposed_no = "PO000012"
    screens.documents |= documents
    screens.rows = {"PO000012": row}

    with pytest.raises(StepFailed, match=message):
        flow.save_order()


@pytest.fixture
def ordered(screens, order):
    """The run's Order is saved and listed with its lines; no Invoice yet."""
    screens.documents["Orders"].append("PO000012")
    screens.lines = [copied_line(item) for item in order.items]
    screens.totals = dict(TOTALS)
    return screens


def invoice_flow(flow):
    flow.order_no = "PO000012"
    return flow


def test_the_invoice_is_checked_paid_and_saved_once(flow, ordered):
    invoice_flow(flow).invoice()

    assert ordered.calls == [
        "create_invoice PO000012",
        "read_currency New Invoice",
        "order_addresses New Invoice",
        "set_paid New Invoice 2026-07-18 678.30",
        "save New Invoice",
        "find_documents WEB-2026-0714-A17",
    ]
    assert flow.invoice_no == "INV000007"
    assert ordered.editors["INV000007"]["Value"] == "€678.30"


def test_an_unpaid_order_leaves_paid_clear(flow, ordered, order):
    flow.order = order.model_copy(update={"paid_status": "UNPAID", "payment_date": None})
    ordered.rows["INV000007"] = {"State": "COMMAND_ERROR"}

    invoice_flow(flow).invoice()

    assert "set_paid" not in " ".join(ordered.calls)
    assert ordered.editors["INV000007"]["paid"] == "no"


@pytest.mark.parametrize(("paid_status", "state"), [("PAID", "COMMAND_ERROR"), ("UNPAID", None)])
def test_an_invoice_listed_with_another_paid_state_fails(flow, ordered, order, paid_status, state):
    if paid_status == "UNPAID":
        flow.order = order.model_copy(update={"paid_status": "UNPAID", "payment_date": None})
    if state:
        ordered.rows["INV000007"] = {"State": state}

    with pytest.raises(StepFailed, match=r"\[Invoice\] INV000007 has the state"):
        invoice_flow(flow).invoice()


def test_an_existing_follow_up_stops_for_review(flow, ordered):
    ordered.follow_up_exists = True

    with pytest.raises(ManualReview, match="already a follow-up"):
        invoice_flow(flow).invoice()


def test_the_debtors_other_payment_method_is_replaced_on_the_invoice(flow, ordered):
    ordered.invoice = {"Payment": "Pay Cash"}

    invoice_flow(flow).invoice()

    calls = ordered.calls
    assert calls.index("set_payment New Invoice Bank Transfer") < calls.index("save New Invoice")
    assert ordered.editors["INV000007"]["Payment"] == "Bank Transfer"
    assert flow.warnings == [
        LOST_DELIVERY,
        "the Debtor pays by 'Pay Cash'; the Invoice is set to the image's 'Bank Transfer'",
    ]


@pytest.mark.parametrize("offered", [["Pay Cash"], ["Bank Transfer", "Bank Transfer"]])
def test_a_payment_method_not_offered_once_stops_for_review(flow, ordered, offered):
    ordered.invoice = {"Payment": "Pay Cash"}
    ordered.payments = offered

    with pytest.raises(ManualReview, match=r"\[Invoice\] the Invoice cannot take 'Bank Transfer'"):
        invoice_flow(flow).invoice()
    assert "save New Invoice" not in ordered.calls


def test_a_payment_method_that_did_not_take_fails_before_save(flow, ordered, monkeypatch):
    ordered.invoice = {"Payment": "Pay Cash"}
    monkeypatch.setattr(ordered, "set_payment", lambda title, method: None)

    with pytest.raises(StepFailed, match="New Invoice shows {'Payment': 'Pay Cash'}"):
        invoice_flow(flow).invoice()
    assert "save New Invoice" not in ordered.calls


def test_a_payment_method_lost_on_save_fails(flow, ordered):
    ordered.after_save = {"Payment": "Pay Cash"}

    with pytest.raises(StepFailed, match="INV000007 shows {'Payment': 'Pay Cash'}"):
        invoice_flow(flow).invoice()


@pytest.mark.parametrize(
    "change", [{"Cust.Ref.": ""}, {"Order Date": "Dec 22, 2026"}, {"Price mode": "---"}]
)
def test_an_invoice_that_copied_wrong_fails_before_save(flow, ordered, change):
    ordered.invoice = change

    with pytest.raises(StepFailed, match=r"\[Invoice\] New Invoice shows"):
        invoice_flow(flow).invoice()
    assert "save New Invoice" not in ordered.calls


def test_a_payment_lost_on_save_fails(flow, ordered):
    ordered.after_save = {"Value": "€0.00"}

    with pytest.raises(StepFailed, match="INV000007 shows {'Value': '€0.00'}"):
        invoice_flow(flow).invoice()


def saved_order(screens, order):
    """What Fakturama holds after an earlier run saved the Order."""
    screens.documents["Orders"].append("PO000012")
    screens.editors["PO000012"] = {
        "No.": "PO000012",
        "Date": "Jul 14, 2026",
        "Cust.Ref.": order.reference,
        "Price mode": "Net",
        "VAT": "With VAT",
    }
    screens.lines = [copied_line(item) for item in order.items]
    screens.totals = dict(TOTALS)


def test_a_fresh_run_makes_the_order_and_its_paid_invoice(flow, stocked):
    stocked.searches = [[NORTHSTAR]]

    result = flow.run()

    assert stocked.shots == [
        "01-documents-check.png",
        "02-order-header.png",
        "03-debtor.png",
        "04-product-chr-erg-01.png",
        "05-line-1.png",
        "06-product-mat-desk-02.png",
        "07-line-2.png",
        "08-order-totals.png",
        "09-save-order.png",
        "10-invoice-inv000007.png",
        "11-invoice.png",
    ]
    # The sample's one difference that does not stop the run.
    assert result == Result("done", "PO000012", "INV000007", [LOST_DELIVERY])
    assert [call for call in stocked.calls if call.startswith(("save", "create"))] == [
        "save New Order",
        "create_invoice PO000012",
        "save New Invoice",
    ]


def test_a_run_stopped_after_saving_the_order_resumes_at_the_invoice(
    flow, stocked, order, tmp_path
):
    stocked.searches = [[NORTHSTAR]]
    stocked.crash_after_save = "New Order"
    with pytest.raises(StepFailed, match="Save Order"):
        flow.run()
    stocked.calls.clear()

    result = Flow(stocked, order, tmp_path / "rerun").run()

    assert result.status == "done"
    assert stocked.documents == {"Orders": ["PO000012"], "Invoices": ["INV000007"]}
    assert stocked.calls[:4] == [
        "find_documents WEB-2026-0714-A17",
        "open_document Orders PO000012",
        "read_currency PO000012",
        "order_addresses PO000012",
    ]
    assert "new_order" not in stocked.calls


def test_an_existing_order_that_differs_stops_for_review(flow, screens, order):
    saved_order(screens, order)
    screens.editors["PO000012"]["Price mode"] = "Gross"

    with pytest.raises(ManualReview, match="Order check"):
        flow.run()
    assert "create_invoice PO000012" not in screens.calls


def test_an_existing_order_in_another_currency_stops_before_the_invoice(flow, screens, order):
    saved_order(screens, order)
    screens.currency = "GBP"

    with pytest.raises(ManualReview, match=r"\[Order check\] the image is in EUR"):
        flow.run()
    assert "create_invoice PO000012" not in screens.calls


def test_a_rerun_after_both_documents_saves_nothing(flow, screens, order):
    saved_order(screens, order)
    screens.documents["Invoices"].append("INV000007")
    screens.editors["INV000007"] = INVOICE | {
        "paid": "yes",
        "at": "Jul 18, 2026",
        "Value": "€678.30",
    }

    result = flow.run()

    assert result == Result("already done", "PO000012", "INV000007", [LOST_DELIVERY])
    assert not [call for call in screens.calls if call.startswith(("save", "create", "new"))]
    # Nothing was saved, so the first search's rows are checked instead of a second search.
    assert len([call for call in screens.calls if call.startswith("find_documents")]) == 1


def test_a_done_order_with_an_unpaid_invoice_stops_for_review(flow, screens, order):
    saved_order(screens, order)
    screens.documents["Invoices"].append("INV000007")
    screens.editors["INV000007"] = dict(INVOICE)

    with pytest.raises(ManualReview, match=r"\[Done check\] INV000007 shows"):
        flow.run()


def test_a_done_invoice_with_another_payment_method_stops_for_review(flow, screens, order):
    saved_order(screens, order)
    screens.documents["Invoices"].append("INV000007")
    screens.editors["INV000007"] = INVOICE | {
        "Payment": "Pay Cash",
        "paid": "yes",
        "at": "Jul 18, 2026",
        "Value": "€678.30",
    }

    with pytest.raises(ManualReview, match=r"\[Done check\] INV000007 shows {'Payment'"):
        flow.run()


def test_an_existing_order_listed_with_another_state_stops_before_the_invoice(flow, screens, order):
    saved_order(screens, order)
    screens.rows["PO000012"] = {"State": "COMMAND_ORDER_DONE"}

    with pytest.raises(ManualReview, match=r"\[Order check\] PO000012 has the state"):
        flow.run()
    assert "create_invoice PO000012" not in screens.calls


def test_a_run_logs_each_step_and_its_decisions(flow, stocked, caplog):
    stocked.searches = [[NORTHSTAR]]

    with caplog.at_level("INFO", logger="image_to_cash"):
        flow.run()

    messages = [record.getMessage() for record in caplog.records]
    assert messages[0] == "Documents check: start"
    assert messages[1].startswith("Documents check: done in ")
    assert messages[2] == "No document has the reference WEB-2026-0714-A17: a fresh start"
    assert "CHR-ERG-01 exists: reusing it" in messages
    assert messages[-1].startswith("Invoice: done in ")


def test_a_stop_is_logged_with_its_reason(flow, screens, caplog):
    with caplog.at_level("INFO", logger="image_to_cash"), pytest.raises(StepFailed):
        with flow.step("Order header"):
            raise UIFailed("Save is missing")

    assert caplog.records[-1].levelname == "ERROR"
    assert caplog.records[-1].getMessage().endswith(": Save is missing")


def shipped(order):
    """The sample with 5 % order discount and 12.90 shipping."""
    return order.model_copy(
        update={
            "order_discount_pct": Decimal("5"),
            "shipping_net": Decimal("12.90"),
            "vat_total": Decimal("105.34"),
            "gross_total": Decimal("659.74"),
        }
    )


def test_the_order_discount_and_shipping_are_typed_before_the_totals_check(
    stocked, order, tmp_path
):
    flow = Flow(stocked, shipped(order), tmp_path / "run")
    stocked.totals |= {"VAT": "€105.34", "Total": "€659.74"}

    flow.lines()

    assert stocked.calls[-2:] == [
        "set_order_discount New Order 5",
        "set_shipping New Order 12.90",
    ]


def test_the_invoice_gets_the_shipping_again(ordered, order, tmp_path):
    flow = invoice_flow(Flow(ordered, shipped(order), tmp_path / "run"))
    ordered.totals |= {
        "Discount": "-5%",
        "Shipping": "€12.90",
        "VAT": "€105.34",
        "Total": "€659.74",
    }
    ordered.invoice = {"paid": "no"}
    ordered.rows = {number: {"Total": "659.74"} for number in ("PO000012", "INV000007")}

    flow.invoice()

    assert ordered.calls[1] == "set_shipping New Invoice 12.90"


def test_a_shipping_that_did_not_take_fails_the_totals(stocked, order, tmp_path):
    flow = Flow(stocked, shipped(order), tmp_path / "run")
    stocked.set_shipping = lambda title, amount: None

    with pytest.raises(StepFailed, match="the totals show"):
        flow.lines()


def test_a_run_stopped_before_save_order_has_no_order_number(flow, monkeypatch):
    def stop():
        raise ManualReview("Debtor", "2 exact matches")

    monkeypatch.setattr(flow, "debtor", stop)

    with pytest.raises(ManualReview):
        flow.run()

    assert flow.order_no is None


def test_a_screenshot_name_keeps_only_safe_characters(flow, screens):
    flow.screenshot("Product ABC/12 x")

    assert screens.shots == ["01-product-abc-12-x.png"]
