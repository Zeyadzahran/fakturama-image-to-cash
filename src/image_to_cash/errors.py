class RunStopped(Exception):
    exit_code = 1

    def __init__(self, step: str, reason: str) -> None:
        super().__init__(f"[{step}] {reason}")
        self.step = step
        self.reason = reason


class ManualReview(RunStopped):
    """A person must decide, e.g. two Debtors match."""

    exit_code = 2


class StepFailed(RunStopped):
    """A step could not be done or verified, e.g. Save showed no sign of success."""

    exit_code = 1


class UIFailed(Exception):
    """Fakturama did not do what the bot asked; the flow reports it as StepFailed of its step."""


class DuplicateContact(UIFailed):
    """Fakturama warns that another contact has the same name and street; a person decides."""


class FollowUpExists(UIFailed):
    """Fakturama warns that the Order already has a follow-up document; a person decides."""


class NumberFormat(UIFailed):
    """Fakturama shows amounts in another format, e.g. 570,00 €; a person changes the setting."""


class NotOffered(UIFailed):
    """A combo offers the wanted item not exactly once, e.g. a missing payment method."""
