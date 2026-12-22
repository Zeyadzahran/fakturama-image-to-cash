from pathlib import Path

from image_to_cash.fakturama.app import App


class Screens:
    """The Fakturama screens the flow uses. Each action checks its result or raises UIFailed."""

    def __init__(self, app: App) -> None:
        self.app = app

    def screenshot(self, path: Path) -> None:
        # A screen grab shows whatever is on top, so Fakturama comes to the front first.
        self.app.front()
        self.app.screenshot(path)
