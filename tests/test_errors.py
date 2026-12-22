import pytest

from image_to_cash.errors import ManualReview, RunStopped, StepFailed


@pytest.mark.parametrize(("error", "exit_code"), [(ManualReview, 2), (StepFailed, 1)])
def test_each_stop_keeps_its_step_reason_and_exit_code(error, exit_code):
    stop = error("Debtor", "two exact matches")

    assert isinstance(stop, RunStopped)
    assert stop.exit_code == exit_code
    assert stop.step == "Debtor"
    assert stop.reason == "two exact matches"
    assert str(stop) == "[Debtor] two exact matches"
