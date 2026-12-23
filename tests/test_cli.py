import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from image_to_cash import cli
from image_to_cash.errors import ManualReview, StepFailed, UIFailed
from image_to_cash.flow import Result


@pytest.fixture
def image(tmp_path):
    path = tmp_path / "order.PNG"
    path.write_bytes(b"png")
    return path


def main(tmp_path, image, outcome, monkeypatch, *extra):
    def fake_run(image, run_dir, replay, state):
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(cli, "run", fake_run)
    code = cli.main([str(image), "--runs", str(tmp_path / "runs"), *extra])
    (run_dir,) = (tmp_path / "runs").iterdir()
    return code, run_dir


DONE = Result("done", "PO000012", "INV000007", [])


@pytest.mark.parametrize(
    ("outcome", "code", "last_line"),
    [
        (DONE, 0, "done: PO000012 and INV000007"),
        (ManualReview("Debtor", "2 exact matches"), 2, "Stopped for review at Debtor"),
        (StepFailed("Save Order", "no sign"), 1, "Failed at Save Order: no sign"),
        (KeyError("Total"), 1, "Unexpected error"),
    ],
)
def test_the_exit_code_and_log_tell_how_the_run_ended(
    tmp_path, image, monkeypatch, outcome, code, last_line
):
    got, run_dir = main(tmp_path, image, outcome, monkeypatch)

    assert got == code
    assert (run_dir / "image.png").read_bytes() == b"png"
    assert last_line in (run_dir / "run.log").read_text(encoding="utf-8")


def test_ctrl_c_still_writes_the_report(tmp_path, image, monkeypatch):
    code, run_dir = main(tmp_path, image, KeyboardInterrupt(), monkeypatch)

    assert code == 1
    assert "Stopped with Ctrl+C" in (run_dir / "run.log").read_text(encoding="utf-8")
    report = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "- Stopped at: **Interrupted**" in report


def test_two_runs_in_the_same_second_get_their_own_folders(tmp_path, image, monkeypatch):
    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 23, 9, 30, 0)

    monkeypatch.setattr(cli, "datetime", Now)
    monkeypatch.setattr(cli, "run", lambda image, run_dir, replay, state: DONE)
    runs = tmp_path / "runs"

    for _ in range(3):
        assert cli.main([str(image), "--runs", str(runs)]) == 0

    folders = sorted(path.name for path in runs.iterdir())
    assert folders == [
        "20261223-093000-order",
        "20261223-093000-order-2",
        "20261223-093000-order-3",
    ]
    assert all((runs / folder / "report.md").exists() for folder in folders)


def test_an_unexpected_error_keeps_its_traceback_in_the_log(tmp_path, image, monkeypatch):
    _, run_dir = main(tmp_path, image, KeyError("Total"), monkeypatch)

    assert "Traceback" in (run_dir / "run.log").read_text(encoding="utf-8")


def test_a_missing_image_is_a_usage_error_with_exit_code_1(tmp_path, capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main([str(tmp_path / "missing.png")])

    assert stop.value.code == 1
    assert "is not a file" in capsys.readouterr().err


def test_fakturama_not_ready_fails_the_preflight_before_gemini(tmp_path, image, monkeypatch):
    monkeypatch.setattr(cli, "extract", lambda image, run_dir, replay: pytest.fail("extracted"))

    def no_fakturama():
        raise UIFailed("Fakturama is not open")

    monkeypatch.setattr(cli, "connect", no_fakturama)

    with pytest.raises(StepFailed, match=r"\[Preflight\] Fakturama is not open"):
        cli.run(image, tmp_path, None, {})


def test_every_run_writes_a_report(tmp_path, image, monkeypatch):
    _, run_dir = main(tmp_path, image, ManualReview("Debtor", "2 exact matches"), monkeypatch)

    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert report["status"] == "review"
    assert report["exit_code"] == 2
    assert report["step"] == "Debtor"
    assert "# Stopped for review (exit code 2)" in (run_dir / "report.md").read_text("utf-8")


def test_a_run_stopped_in_the_flow_reports_the_order_and_what_the_flow_had(
    tmp_path, image, order, monkeypatch
):
    def fake_run(image, run_dir, replay, state):
        state["order"] = order
        state["flow"] = SimpleNamespace(
            order_no="PO000012", invoice_no=None, warnings=["Fakturama dropped the e-mail"]
        )
        raise StepFailed("Invoice", "the paid box did not stay checked")

    monkeypatch.setattr(cli, "run", fake_run)
    code = cli.main([str(image), "--runs", str(tmp_path / "runs")])

    (run_dir,) = (tmp_path / "runs").iterdir()
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert code == 1
    assert (report["order_no"], report["invoice_no"]) == ("PO000012", None)
    assert report["warnings"] == ["Fakturama dropped the e-mail"]
    assert report["order"]["reference"] == "WEB-2026-0714-A17"


def test_a_run_stopped_before_the_flow_reports_the_extraction_warnings(
    tmp_path, image, monkeypatch
):
    def fake_run(image, run_dir, replay, state):
        state["warnings"] = ["company='Café' is in the image text only without accents"]
        raise ManualReview("Order check", "the net total does not add up")

    monkeypatch.setattr(cli, "run", fake_run)
    cli.main([str(image), "--runs", str(tmp_path / "runs")])

    (run_dir,) = (tmp_path / "runs").iterdir()
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert report["warnings"] == ["company='Café' is in the image text only without accents"]
