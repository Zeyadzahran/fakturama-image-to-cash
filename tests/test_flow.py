import pytest

from image_to_cash.errors import ManualReview, StepFailed, UIFailed
from image_to_cash.flow import Flow


class FakeScreens:
    """Stands in for fakturama.screens.Screens: scripted answers, and a log of every call."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.screenshot_fails = False

    def screenshot(self, path):
        self.calls.append("screenshot")
        if self.screenshot_fails:
            raise UIFailed("cannot find the Fakturama window")
        path.write_bytes(b"png")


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
