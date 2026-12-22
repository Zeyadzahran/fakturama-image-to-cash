"""Drive the real Fakturama. Open it on the test workspace with no editor open, then run
uv run pytest -m live, and do not touch the keyboard or mouse until it ends."""

import time
from decimal import Decimal

import pytest
import win32api
import win32con
import win32gui

from image_to_cash.errors import ManualReview, StepFailed, UIFailed
from image_to_cash.fakturama.app import WM_INPUTLANGCHANGEREQUEST, connect, keyboard_language
from image_to_cash.fakturama.controls import field_after_label, find, wait_until
from image_to_cash.fakturama.grids import DOCUMENTS, ITEMS
from image_to_cash.fakturama.screens import Screens, grid_pane
from image_to_cash.flow import Flow, Result
from image_to_cash.order.checks import PAYMENT_CODES

pytestmark = pytest.mark.live


@pytest.fixture
def app():
    app = connect()
    app.preflight()
    return app


def test_screenshot_of_the_main_window(app, tmp_path):
    app.screenshot(tmp_path / "main.png")

    assert (tmp_path / "main.png").stat().st_size > 0


def test_front_switches_an_arabic_keyboard_to_english(app):
    app.main().set_focus()
    window = win32gui.GetForegroundWindow()
    arabic = win32api.LoadKeyboardLayout("00000401", win32con.KLF_ACTIVATE)
    win32api.PostMessage(window, WM_INPUTLANGCHANGEREQUEST, 0, arabic)
    wait_until(lambda: keyboard_language(window) == 0x0401, 3, "an Arabic keyboard")

    app.front()

    assert keyboard_language(window) == 0x0409


def new_order(app):
    app.front()
    find(app.main(), "Create: New Order", "Button").invoke()
    return app.editor("New Order")


def discard(app, title="New Order"):
    """Close an editor a test changed: untick it in Save Parts, then OK (saves nothing)."""
    app.show(title)
    app.keys("^w")
    parts = wait_until(app.dialogs, 5, "Save Parts")[0]
    find(parts, title, "ListItem").iface_selection_item.Select()
    app.keys(" ")  # UIA cannot read the tick; Space clears it, as seen on screen
    find(parts, "OK", "Button").invoke()
    wait_until(lambda: f"*{title}" not in app.tabs(), 3, f"{title} to close")


def test_close_editor_closes_an_untouched_editor(app):
    new_order(app)

    app.close_editor("New Order")

    assert "New Order" not in app.tabs()


def test_type_and_paste_with_read_back(app):
    order = new_order(app)

    app.set_text(find(order, "Cust.Ref.", "Edit"), "WEB-2026-0714-A17")
    # Typing into the segmented Date field gave "Dec 21, 1420"; pasting works.
    app.set_text(field_after_label(order, "Date"), "Jul 14, 2026", paste=True)

    with pytest.raises(UIFailed, match="unsaved changes"):
        app.close_editor("New Order")
    discard(app)
    app.preflight()


def documents(app):
    """The Documents view showing all Orders: (the view, its grid pane)."""
    app.front()
    # Another view (terms of payment) may be in front of Documents in the same panel.
    app.click(find(app.main(), "Documents", "Text"))
    view = wait_until(
        lambda: app.main().descendants(title="Documents", control_type="Tab"), 5, "Documents"
    )[0]
    app.click(find(view, "Orders", "TreeItem"))
    # A search left by a stopped run would hide orders.
    app.set_text(find(view, None, "Edit"), "", commit="")
    return view, grid_pane(view)


def test_read_every_order_in_documents(app):
    _view, grid = documents(app)

    rows = app.read_rows(grid, DOCUMENTS, click_column="Document")

    assert len(rows) >= 8
    assert rows[0]["Document"] == "PO000001"
    assert rows[0]["Cust.Ref."] == "WEB-2026-0714-A17"
    assert len({row["Document"] for row in rows}) == len(rows)


def test_an_empty_search_result_is_read_without_copying(app):
    view, grid = documents(app)
    search = field_after_label(view, "Search:")

    # The search box reads back empty once it loses focus, so it is read back before Tab.
    app.set_text(search, "NO-SUCH-REFERENCE", commit="")
    try:
        assert app.read_rows(grid, DOCUMENTS, click_column="Document") == []
        assert app.dialogs() == []
    finally:
        app.set_text(search, "", commit="")


def test_edit_an_items_cell_then_discard_it(app):
    _view, grid = documents(app)
    # An earlier read may have scrolled the grid down.
    app.click_at(app.grid(grid).point(0, "Document"))
    app.keys("^{HOME}")
    app.click_at(app.grid(grid).point(0, "Document"), double=True)
    order = app.editor("PO000001", timeout=10)
    items = max(
        (pane for pane in order.descendants(control_type="Pane") if not pane.children()),
        key=lambda pane: pane.rectangle().height(),
    )

    row = app.edit_cell(items, 0, "Qty.", "3", ITEMS)

    assert (row["Item No."], row["Qty."], row["Price"]) == ("CHR-ERG-01", "3.00", "EUR 675")
    discard(app, "PO000001")
    _view, grid = documents(app)
    assert app.read_rows(grid, DOCUMENTS, "Document")[0]["Total"] == "450.0"


def test_save_a_throwaway_order_with_proof(app):
    reference = f"TEST-SAVE-{time.strftime('%H%M%S')}"
    order = new_order(app)
    app.set_text(find(order, "Cust.Ref.", "Edit"), reference)

    title = app.save("New Order")

    assert title.startswith("PO")
    assert not find(app.main(), "Save the current contents", "Button").is_enabled()
    app.close_editor(title)
    _view, grid = documents(app)
    rows = app.read_rows(grid, DOCUMENTS, "Document")
    assert [row["Document"] for row in rows if row["Cust.Ref."] == reference] == [title]


def test_find_documents_by_reference(app):
    screens = Screens(app)

    found = screens.find_documents("WEB-2026-0714-A17")

    assert [row["Document"] for row in found["Orders"]] == ["PO000001"]
    assert found["Invoices"] == []
    assert screens.find_documents("NO-SUCH-REFERENCE") == {"Orders": [], "Invoices": []}
    assert app.dialogs() == []


def test_fill_the_order_header(app, order):
    screens = Screens(app)

    number = screens.new_order()
    try:
        screens.fill_order_header(order.order_date, order.reference)
        header = screens.read_document("New Order")
    finally:
        discard(app)

    assert header == {
        "No.": number,
        "Date": "Jul 14, 2026",
        "Cust.Ref.": "WEB-2026-0714-A17",
        "Price mode": "Net",
        "VAT": "With VAT",
    }


def close_order(app, screens):
    """Leave Fakturama clean after a test: no selector, no New Order, nothing saved."""
    if screens.selectors():
        screens.cancel_selector()
    if "*New Order" in app.tabs():
        discard(app)
    elif "New Order" in app.tabs():
        app.show("New Order")
        app.close_editor("New Order")


def test_a_debtor_with_another_delivery_address_stops_for_review(app, order, tmp_path):
    # The workspace's CUST000001 is Northstar Office GmbH, Marta Klein, with one address.
    screens = Screens(app)
    screens.new_order()
    try:
        with pytest.raises(ManualReview) as stop:
            Flow(screens, order, tmp_path).debtor()
    finally:
        close_order(app, screens)

    assert "addresses differ from the image" in stop.value.reason
    assert (tmp_path / "01-debtor.png").exists()


def test_create_a_debtor_and_its_payment_method_then_reuse_it(app, order, tmp_path, monkeypatch):
    # Saves one Debtor and one payment method in the test workspace on every run.
    stamp = time.strftime("%H%M%S")
    company = f"Test Debtor {stamp} GmbH"
    order = order.model_copy(
        update={
            "company": company,
            "billing": order.billing.model_copy(update={"name": company}),
            # A new person: the same name and street as a saved contact opens a warning.
            "last_name": f"Klein{stamp}",
            "payment_method": f"Test Payment {stamp}",
        }
    )
    monkeypatch.setitem(PAYMENT_CODES, order.payment_method, "Credit transfer")
    screens = Screens(app)

    flow = Flow(screens, order, tmp_path / "create")
    screens.new_order()
    try:
        flow.debtor()
    finally:
        close_order(app, screens)
    assert flow.warnings == ["Fakturama dropped the e-mail 'marta.klein@example.test' on Save"]

    def no_create():
        raise AssertionError("a second Debtor was started")

    monkeypatch.setattr(screens, "open_new_debtor", no_create)
    screens.new_order()
    try:
        Flow(screens, order, tmp_path / "reuse").debtor()
    finally:
        close_order(app, screens)
    app.preflight()


def test_a_product_with_another_vat_stops_for_review(app, order, tmp_path):
    # The workspace's CHR-ERG-01 is Tax-free; the image says 19 %.
    with pytest.raises(ManualReview, match="the product has the VAT 'Tax-free'"):
        Flow(Screens(app), order, tmp_path).product(order.items[0])
    app.preflight()


def test_a_run_resumes_after_the_order_then_finds_both_documents(app, order, tmp_path, monkeypatch):
    # Saves one Debtor, one Product, one Order and its paid Invoice in the test workspace.
    stamp = time.strftime("%H%M%S")
    company = f"Test Run {stamp} GmbH"
    new = order.items[0].model_copy(
        update={"sku": f"TEST-{stamp}", "description": f"Chair {stamp}"}
    )
    # FO-A exists at 250.00 net: the line gets the image's 40.00, with a warning.
    reused = order.items[1].model_copy(update={"sku": "FO-A", "description": "Field order A"})
    order = order.model_copy(
        update={
            "reference": f"TEST-RUN-{stamp}",
            "company": company,
            "billing": order.billing.model_copy(update={"name": company}),
            "last_name": f"Klein{stamp}",
            "items": [new, reused],
        }
    )
    screens = Screens(app)

    def stop_before_the_invoice(flow):
        raise StepFailed("Invoice", "stopped by the test")

    first = Flow(screens, order, tmp_path / "first")
    with monkeypatch.context() as patch:
        patch.setattr(Flow, "invoice", stop_before_the_invoice)
        with pytest.raises(StepFailed, match="stopped by the test"):
            first.run()
    assert first.warnings == [
        "Fakturama dropped the e-mail 'marta.klein@example.test' on Save",
        "FO-A costs 297.50 gross in Fakturama, not 47.60; the line gets the image's net price "
        "40.00",
    ]

    second = Flow(screens, order, tmp_path / "second").run()
    third = Flow(screens, order, tmp_path / "third").run()

    assert second == Result("done", first.order_no, second.invoice_no, [])
    assert third == Result("already done", first.order_no, second.invoice_no, [])
    for title in (second.order_no, second.invoice_no):
        screens.close_editor(title)
    app.preflight()


def test_an_order_discount_and_shipping_reach_the_order_and_the_invoice(app, order, tmp_path):
    # Saves one Debtor, one Product, one Order and its paid Invoice in the test workspace.
    stamp = time.strftime("%H%M%S")
    company = f"Ship Run {stamp} GmbH"
    new = order.items[0].model_copy(
        update={"sku": f"SHIP-{stamp}", "description": f"Chair {stamp}"}
    )
    reused = order.items[1].model_copy(update={"sku": "FO-A", "description": "Field order A"})
    # 570.00 less 5 % is 541.50; with 12.90 shipping, 554.40 is taxed at 19 %.
    order = order.model_copy(
        update={
            "reference": f"TEST-SHIP-{stamp}",
            "company": company,
            "billing": order.billing.model_copy(update={"name": company}),
            "last_name": f"Klein{stamp}",
            "items": [new, reused],
            "order_discount_pct": Decimal("5"),
            "shipping_net": Decimal("12.90"),
            "vat_total": Decimal("105.34"),
            "gross_total": Decimal("659.74"),
        }
    )
    screens = Screens(app)

    first = Flow(screens, order, tmp_path / "first").run()
    again = Flow(screens, order, tmp_path / "again").run()

    assert first.status == "done"
    assert again == Result("already done", first.order_no, first.invoice_no, [])
    for title in (first.order_no, first.invoice_no):
        screens.close_editor(title)
    app.preflight()
