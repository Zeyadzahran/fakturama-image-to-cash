"""Run one order image: read it, then make its Order and paid Invoice in Fakturama."""

import argparse
import logging
import shutil
import sys
from datetime import datetime
from pathlib import Path

from image_to_cash.errors import RunStopped, StepFailed, UIFailed
from image_to_cash.extraction.extract import extract
from image_to_cash.fakturama.app import connect
from image_to_cash.fakturama.screens import Screens
from image_to_cash.flow import Flow, Result, log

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


def run(image: Path, run_dir: Path, replay: Path | None) -> Result:
    """Read the image, then run the flow on the Fakturama that is open."""
    order = extract(image, run_dir, replay)
    log.info(
        "Read %s: %s, %d lines, %s gross",
        image.name,
        order.reference,
        len(order.items),
        order.gross_total,
    )
    try:
        app = connect()
        app.preflight()
    except UIFailed as error:
        raise StepFailed(PREFLIGHT, str(error)) from error
    return Flow(Screens(app), order, run_dir).run()


def start_log(path: Path) -> list[logging.Handler]:
    """Log to the run folder with times, and to the console without."""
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
    run_dir = args.runs / f"{datetime.now():%Y%m%d-%H%M%S}-{args.image.stem}"
    run_dir.mkdir(parents=True)
    shutil.copy2(args.image, run_dir / f"image{args.image.suffix.lower()}")
    handlers = start_log(run_dir / "run.log")
    try:
        result = run(args.image, run_dir, args.replay)
        log.info("%s: %s and %s, in %s", result.status, result.order_no, result.invoice_no, run_dir)
        code = 0
    except RunStopped as stop:
        kind = "Stopped for review" if stop.exit_code == 2 else "Failed"
        log.error("%s at %s: %s (see %s)", kind, stop.step, stop.reason, run_dir)
        code = stop.exit_code
    except Exception:
        # A bug, not a decision: the traceback goes to run.log.
        log.exception("Unexpected error; see %s", run_dir / "run.log")
        code = 1
    finally:
        for handler in handlers:
            log.removeHandler(handler)
            handler.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
