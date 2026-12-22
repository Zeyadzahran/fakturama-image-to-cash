import pytest

from image_to_cash.errors import ManualReview, StepFailed, UIFailed
from image_to_cash.flow import Existing, Flow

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
        self.documents = {"Orders": [], "Invoices": []}
        self.header = {}
        self.searches = []  # rows of the address selector, one list per search
        self.addresses = {}

    def screenshot(self, path):
        self.calls.append("screenshot")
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

    def read_order_header(self):
        return dict(self.header)

    def search_addresses(self, company):
        self.calls.append(f"search_addresses {company}")
        return self.searches.pop(0)

    def pick_address(self, index, row):
        self.calls.append(f"pick_address {index} {row['No.']}")

    def order_addresses(self):
        self.calls.append("order_addresses")
        return self.addresses

    def find_documents(self, reference):
        self.calls.append(f"find_documents {reference}")
        return {
            node: [{"Document": number, "Cust.Ref.": reference} for number in numbers]
            for node, numbers in self.documents.items()
        }


@pytest.fixture
def screens(order):
    screens = FakeScreens()
    screens.addresses = {
        "Invoice addr.": tab_text(order.billing),
        "Delivery addr.": tab_text(order.delivery),
    }
    return screens


@pytest.fixture
def flow(screens, order, tmp_path):
    return Flow(screens, order, tmp_path / "run")


def test_a_step_that_works_takes_no_screenshot(flow, screens):
    with flow.step("Order header"):
        pass

    assert screens.calls == []


def test_a_ui_failure_becomes_a_step_failure_with_a_screenshot(flow, tmp_path):
    with pytest.raises(StepFailed, match=r"\[Order header\] Save is missing"):
        with flow.step("Order header"):
            raise UIFailed("Save is missing")

    assert (tmp_path / "run" / "01-order-header.png").read_bytes() == b"png"


def test_a_review_stop_keeps_its_kind_and_gets_a_screenshot(flow, screens):
    with pytest.raises(ManualReview):
        with flow.step("Debtor"):
            raise ManualReview("Debtor", "2 exact matches")

    assert screens.calls == ["screenshot"]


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
    assert screens.calls[-1] == "screenshot"


def test_the_header_keeps_the_proposed_number(flow, screens):
    assert flow.order_header() == "PO000012"
    assert screens.header["Date"] == "Jul 14, 2026"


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
        "order_addresses",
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


def test_a_debtor_with_another_delivery_address_stops_for_review(flow, screens, order):
    screens.searches = [[NORTHSTAR]]
    screens.addresses["Delivery addr."] = tab_text(order.billing)

    with pytest.raises(ManualReview, match="addresses differ from the image.*Delivery addr."):
        flow.debtor()
