from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from image_to_cash.errors import StepFailed, UIFailed
from image_to_cash.order.model import Order

if TYPE_CHECKING:
    # Only for type hints: the flow never imports pywinauto, so the tests run it with a fake.
    from image_to_cash.fakturama.screens import Screens


class Flow:
    """The steps of one run and their decisions: reuse, create, or stop."""

    def __init__(self, screens: "Screens", order: Order, run_dir: Path) -> None:
        self.screens = screens
        self.order = order
        self.run_dir = run_dir
        self.warnings: list[str] = []
        self.shots = 0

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
