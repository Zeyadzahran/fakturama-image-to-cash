from collections.abc import Iterator
from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

from image_to_cash.errors import ManualReview, StepFailed, UIFailed
from image_to_cash.order.model import Order

if TYPE_CHECKING:
    # Only for type hints: the flow never imports pywinauto, so the tests run it with a fake.
    from image_to_cash.fakturama.screens import Screens


class Existing(Enum):
    """What Fakturama already has for the order's reference."""

    FRESH = "nothing yet"
    ORDER_ONLY = "the Order, without its Invoice"
    DONE = "the Order and its Invoice"


class Flow:
    """The steps of one run and their decisions: reuse, create, or stop."""

    def __init__(self, screens: "Screens", order: Order, run_dir: Path) -> None:
        self.screens = screens
        self.order = order
        self.run_dir = run_dir
        self.warnings: list[str] = []
        self.shots = 0
        self.order_no: str | None = None
        self.invoice_no: str | None = None

    @contextmanager
    def step(self, name: str) -> Iterator[None]:
        """Run one step; on any stop, take a screenshot and name the step in the error."""
        try:
            yield
        except UIFailed as error:
            self.screenshot(name)
            raise StepFailed(name, str(error)) from error
        except Exception:
            self.screenshot(name)
            raise

    def screenshot(self, name: str) -> None:
        self.shots += 1
        path = self.run_dir / f"{self.shots:02d}-{name.lower().replace(' ', '-')}.png"
        try:
            self.run_dir.mkdir(parents=True, exist_ok=True)
            self.screens.screenshot(path)
        except Exception as error:
            # A lost screenshot must not hide the stop it was taken for.
            self.warnings.append(f"no screenshot of {name}: {error!r}")

    def check_documents(self) -> Existing:
        """Search Documents for the reference, so a rerun never makes a second Order."""
        reference = self.order.reference
        with self.step("Documents check"):
            found = self.screens.find_documents(reference)
            orders = [row["Document"] for row in found["Orders"]]
            invoices = [row["Document"] for row in found["Invoices"]]
            if len(orders) > 1 or len(invoices) > 1 or (invoices and not orders):
                raise ManualReview(
                    "Documents check", f"{reference} has Orders {orders} and Invoices {invoices}"
                )
        if not orders:
            return Existing.FRESH
        self.order_no = orders[0]
        if not invoices:
            return Existing.ORDER_ONLY
        self.invoice_no = invoices[0]
        return Existing.DONE
