import pytest

from image_to_cash.errors import ManualReview, StepFailed, UIFailed
from image_to_cash.flow import Existing, Flow


class FakeScreens:
    """Stands in for fakturama.screens.Screens: scripted answers, and a log of every call."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.screenshot_fails = False
        self.documents = {"Orders": [], "Invoices": []}

    def screenshot(self, path):
        self.calls.append("screenshot")
        if self.screenshot_fails:
            raise UIFailed("cannot find the Fakturama window")
        path.write_bytes(b"png")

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
