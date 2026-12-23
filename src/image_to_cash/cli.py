"""Run one order image: read it, then make its Order and paid Invoice in Fakturama."""

import argparse
import itertools
import logging
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from image_to_cash.errors import RunStopped, StepFailed, UIFailed
from image_to_cash.extraction.extract import extract
from image_to_cash.fakturama.app import connect
from image_to_cash.fakturama.screens import Screens
from image_to_cash.flow import Flow, Result, log
from image_to_cash.report import Outcome, write_report

PREFLIGHT = "Preflight"


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # argparse exits with 2 on a usage error, but 2 means "a person must review".
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = Parser(prog="image-to-cash", description=__doc__)
    parser.add_argument("image", type=Path, help="the order image (PNG, JPEG or WebP)")
    parser.add_argument(
        "--replay",
        type=Path,
        help="a saved extraction.json to use instead of calling Gemini (no API key needed)",
    )
    parser.add_argument(
        "--runs", type=Path, default=Path("runs"), help="where run folders go (default: runs)"
    )
    args = parser.parse_args(argv)
    for path in (args.image, args.replay):
        if path and not path.is_file():
            parser.error(f"{path} is not a file")
    return args


def run(image: Path, run_dir: Path, replay: Path | None, state: dict) -> Result:
    """Fakturama is checked first, so a run that cannot go on stops before the Gemini call.
    state keeps the order and the flow, so a stopped run's report still has them.
    """
    try:
        app = connect()
        app.preflight()
    except UIFailed as error:
        raise StepFailed(PREFLIGHT, str(error)) from error
    warnings = state["warnings"] = []
    order = state["order"] = extract(image, run_dir, replay, warnings=warnings)
    log.info(
        "Read %s: %s, %d lines, %s gross",
        image.name,
        order.reference,
        len(order.items),
        order.gross_total,
    )
    flow = state["flow"] = Flow(Screens(app), order, run_dir)
    flow.warnings = warnings  # the report lists the extraction's warnings with the flow's
    return flow.run()


def new_run_dir(runs: Path, stem: str) -> Path:
    """A new folder for the run; another run in the same second gets -2, -3 and so on."""
    name = f"{datetime.now():%Y%m%d-%H%M%S}-{stem}"
    for number in itertools.count(1):
        path = runs / (name if number == 1 else f"{name}-{number}")
        try:
            # mkdir fails if the folder exists, also when another run made it a moment ago.
            path.mkdir(parents=True)
            return path
        except FileExistsError:
            continue
    raise AssertionError("unreachable")


def start_log(path: Path) -> list[logging.Handler]:
    file = logging.FileHandler(path, encoding="utf-8")
    file.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(message)s"))
    for handler in (file, console):
        log.addHandler(handler)
    log.setLevel(logging.INFO)
    return [file, console]


def main(argv: list[str] | None = None) -> int:
    """Exit code 0: done or already done. 2: a person must review. 1: a step failed."""
    args = parse_args(argv)
    run_dir = new_run_dir(args.runs, args.image.stem)
    handlers = start_log(run_dir / "run.log")
    state: dict = {}
    start = time.monotonic()
    try:
        shutil.copy2(args.image, run_dir / f"image{args.image.suffix.lower()}")
        result = run(args.image, run_dir, args.replay, state)
        log.info("%s: %s and %s, in %s", result.status, result.order_no, result.invoice_no, run_dir)
        outcome = Outcome(result.status, 0, 0)
    except RunStopped as stop:
        kind = "Stopped for review" if stop.exit_code == 2 else "Failed"
        log.error("%s at %s: %s (see %s)", kind, stop.step, stop.reason, run_dir)
        status = "review" if stop.exit_code == 2 else "failed"
        outcome = Outcome(status, stop.exit_code, 0, stop.step, stop.reason)
    except KeyboardInterrupt:
        # An operator stops a bot that misbehaves: that is when the report matters most.
        log.error("Stopped with Ctrl+C (see %s)", run_dir)
        outcome = Outcome("failed", 1, 0, "Interrupted", "stopped with Ctrl+C")
    except Exception as error:
        # A bug, not a decision: the traceback goes to run.log.
        log.exception("Unexpected error; see %s", run_dir / "run.log")
        outcome = Outcome("failed", 1, 0, "Unexpected error", repr(error))
    finally:
        for handler in handlers:
            log.removeHandler(handler)
            handler.close()
    outcome.seconds = time.monotonic() - start
    outcome.warnings = state.get("warnings", [])
    if flow := state.get("flow"):
        outcome.order_no, outcome.invoice_no = flow.order_no, flow.invoice_no
        outcome.warnings = flow.warnings
    write_report(run_dir, outcome, state.get("order"))
    return outcome.exit_code


if __name__ == "__main__":
    sys.exit(main())
