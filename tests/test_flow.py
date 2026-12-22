import pytest

from image_to_cash.errors import ManualReview, StepFailed, UIFailed
from image_to_cash.flow import Existing, Flow


class FakeScreens:
    """Stands in for fakturama.screens.Screens: scripted answers, and a log of every call."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.screenshot_fails = False
        self.documents = {"Orders": [], "Invoices": []}
        self.header = {}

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

    def find_documents(self, reference):
        self.calls.append(f"find_documents {reference}")
        return {
            node: [{"Document": number, "Cust.Ref.": reference} for number in numbers]
            for node, numbers in self.documents.items()
        }


@pytest.fixture
def screens():
    return FakeScreens()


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
