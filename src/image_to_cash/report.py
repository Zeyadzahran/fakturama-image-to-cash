"""The report a run leaves in its folder: report.json for tools, report.md for people."""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from image_to_cash.order.model import Order

TITLES = {
    "done": "Done",
    "already done": "Already done: nothing saved",
    "review": "Stopped for review",
    "failed": "Failed",
}


@dataclass
class Outcome:
    status: str  # one of TITLES
    exit_code: int
    seconds: float
    step: str | None = None  # where a stopped run stopped
    reason: str | None = None
    order_no: str | None = None
    invoice_no: str | None = None
    warnings: list[str] = field(default_factory=list)


def write_report(run_dir: Path, outcome: Outcome, order: Order | None) -> None:
    # Step screenshots are numbered; image.png is the order image.
    shots = sorted(path.name for path in run_dir.glob("[0-9]*.png"))
    data = asdict(outcome) | {"screenshots": shots}
    if order:
        data["order"] = summary(order)
    (run_dir / "report.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    (run_dir / "report.md").write_text(markdown(outcome, order, shots), encoding="utf-8")


def summary(order: Order) -> dict[str, str]:
    return {
        "reference": order.reference,
        "order date": f"{order.order_date}",
        "customer": f"{order.company}, {order.first_name} {order.last_name}",
        "lines": ", ".join(f"{item.quantity} x {item.sku}" for item in order.items),
        "net": f"{order.net_total}",
        "VAT": f"{order.vat_total}",
        **({"order discount": f"{order.order_discount_pct}%"} if order.order_discount_pct else {}),
        **({"shipping": f"{order.shipping_net}"} if order.shipping_net else {}),
        "gross": f"{order.gross_total}",
        "payment": f"{order.payment_method}, {order.paid_status}"
        + (f" on {order.payment_date}" if order.payment_date else ""),
    }


def markdown(outcome: Outcome, order: Order | None, shots: list[str]) -> str:
    lines = [f"# {TITLES[outcome.status]} (exit code {outcome.exit_code})", ""]
    if outcome.step:
        lines += [f"- Stopped at: **{outcome.step}**", f"- Reason: {outcome.reason}"]
    if outcome.order_no:
        lines.append(f"- Order: {outcome.order_no}")
    if outcome.invoice_no:
        lines.append(f"- Invoice: {outcome.invoice_no}")
    lines.append(f"- Run time: {outcome.seconds:.0f} s")
    if order:
        lines += ["", "## The image", "", "| Field | Value |", "| --- | --- |"]
        lines += [f"| {name} | {value} |" for name, value in summary(order).items()]
    if outcome.warnings:
        lines += ["", "## Warnings", ""] + [f"- {warning}" for warning in outcome.warnings]
    if shots:
        lines += ["", "## Screenshots", ""]
        lines += [f"- [{name.removesuffix('.png')}]({name})" for name in shots]
    return "\n".join(lines) + "\n"
