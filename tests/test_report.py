import json

from image_to_cash.report import Outcome, write_report


def test_a_done_run_reports_both_documents_the_image_and_the_screenshots(tmp_path, order):
    (tmp_path / "02-invoice.png").write_bytes(b"png")
    (tmp_path / "01-documents-check.png").write_bytes(b"png")
    (tmp_path / "image.png").write_bytes(b"png")
    outcome = Outcome("done", 0, 61.2, order_no="PO000012", invoice_no="INV000007")

    write_report(tmp_path, outcome, order)

    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["screenshots"] == ["01-documents-check.png", "02-invoice.png"]
    assert report["order"]["gross"] == "678.30"
    text = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert text.startswith("# Done (exit code 0)")
    assert "- Invoice: INV000007" in text
    assert "| reference | WEB-2026-0714-A17 |" in text
    assert "- [01-documents-check](01-documents-check.png)" in text


def test_a_stopped_run_reports_where_and_why_and_its_warnings(tmp_path):
    outcome = Outcome(
        "review",
        2,
        3.0,
        "Product CHR-ERG-01",
        "the product has the VAT 'Tax-free'",
        warnings=["Fakturama dropped the e-mail"],
    )

    write_report(tmp_path, outcome, None)

    text = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "- Stopped at: **Product CHR-ERG-01**" in text
    assert "- Fakturama dropped the e-mail" in text
    assert "## The image" not in text
