import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

from image_to_cash.compare import (
    EMAIL,
    HEADER_MODES,
    addresses_problem,
    debtor_fields,
    debtor_problem,
    header_problem,
    line_differences,
    lines_problem,
    listed_problem,
    lost_names,
    paid_problem,
    totals_problem,
)
from image_to_cash.errors import (
    DuplicateContact,
    FollowUpExists,
    ManualReview,
    NotOffered,
    NumberFormat,
    RunStopped,
    StepFailed,
    UIFailed,
)
from image_to_cash.fakturama.formats import (
    NEW_INVOICE,
    NEW_ORDER,
    PAYMENT_TERMS,
    STANDARD_CODE,
    STANDARD_RATE,
    fakturama_date,
    gross_price,
    parse_money,
    parse_vat,
    vat_name,
)
from image_to_cash.order.checks import PAYMENT_CODES
from image_to_cash.order.matching import match_exact
from image_to_cash.order.model import Item, Order

if TYPE_CHECKING:
    # Only for type hints: the flow never imports pywinauto, so the tests run it with a fake.
    from image_to_cash.fakturama.screens import Screens

log = logging.getLogger("image_to_cash")

# A Debtor with these fields and other details is a near match: a person must decide.
DEBTOR_KEY = ("Company", "First Name", "Name")


class Existing(Enum):
    """What Fakturama already has for the order's reference."""

    FRESH = "nothing yet"
    ORDER_ONLY = "the Order, without its Invoice"
    DONE = "the Order and its Invoice"


@dataclass
class Result:
    """How a run ended without a stop: the documents, and what did not stop it."""

    status: str  # "done", or "already done" when a rerun found both documents
    order_no: str
    invoice_no: str
    warnings: list[str]


class Flow:
    """The steps of one run and their decisions: reuse, create, or stop."""

    def __init__(self, screens: "Screens", order: Order, run_dir: Path) -> None:
        self.screens = screens
        self.order = order
        self.run_dir = run_dir
        self.warnings: list[str] = []
        self.shots = 0
        self.found: dict[str, list[dict[str, str]]] = {}  # the Documents check's rows
        self.order_no: str | None = None  # once saved, or found in Documents
        self.proposed_no: str | None = None  # the number a New Order shows before Save
        self.invoice_no: str | None = None

    @contextmanager
    def step(self, name: str) -> Iterator[None]:
        """Run one step and take its screenshot; on a stop, name the step in the error."""
        log.info("%s: start", name)
        start = time.monotonic()
        try:
            yield
        except UIFailed as error:
            log.error("%s: failed after %.1f s: %s", name, time.monotonic() - start, error)
            self.screenshot(name)
            raise StepFailed(name, str(error)) from error
        except Exception as error:
            log.error("%s: stopped after %.1f s: %s", name, time.monotonic() - start, error)
            self.screenshot(name)
            raise
        log.info("%s: done in %.1f s", name, time.monotonic() - start)
        self.screenshot(name)

    def warn(self, warning: str) -> None:
        """Note a difference that does not stop the run; the report lists it."""
        log.warning(warning)
        self.warnings.append(warning)

    def screenshot(self, name: str) -> None:
        self.shots += 1
        # A SKU may hold characters a file name cannot, like "/".
        slug = re.sub(r"[^a-z0-9.]+", "-", name.lower())
        path = self.run_dir / f"{self.shots:02d}-{slug}.png"
        try:
            self.run_dir.mkdir(parents=True, exist_ok=True)
            self.screens.screenshot(path)
        except Exception as error:
            # A lost screenshot must not hide the stop it was taken for.
            self.warn(f"no screenshot of {name}: {error!r}")

    def run(self) -> Result:
        """The whole flow, from where Fakturama says the order stands.

        Fakturama is the source of truth: an Order without its Invoice is checked and then
        gets its Invoice, and an order with both is checked and left as it is.
        """
        existing = self.check_documents()
        if existing is Existing.FRESH:
            self.proposed_no = self.order_header()
            self.debtor()
            self.lines()
            self.save_order()
        elif existing is Existing.ORDER_ONLY:
            with self.step("Order check"):
                self.screens.open_document("Orders", self.order_no)
                # Changed by hand, or another order with the same reference: a person decides.
                self.check_document(self.order_no, "Order check", ManualReview)
                self.screenshot(f"Order {self.order_no}")
                # Nothing was saved since the Documents check, so its rows still hold.
                self.check_listed("Order check", ManualReview, self.found)
        if existing is not Existing.DONE:
            self.invoice()
            return Result("done", self.order_no, self.invoice_no, self.warnings)
        with self.step("Done check"):
            for node, number in (("Orders", self.order_no), ("Invoices", self.invoice_no)):
                self.screens.open_document(node, number)
                self.check_document(number, "Done check", ManualReview)
                if node == "Invoices":
                    self.check_paid(number, "Done check", ManualReview)
                self.screenshot(f"{node[:-1]} {number}")
            self.check_listed("Done check", ManualReview, self.found)
        return Result("already done", self.order_no, self.invoice_no, self.warnings)

    def check_documents(self) -> Existing:
        """Search Documents for the reference, so a rerun never makes a second Order."""
        reference = self.order.reference
        with self.step("Documents check"):
            self.found = found = self.screens.find_documents(reference)
            orders = [row["Document"] for row in found["Orders"]]
            invoices = [row["Document"] for row in found["Invoices"]]
            if len(orders) > 1 or len(invoices) > 1 or (invoices and not orders):
                raise ManualReview(
                    "Documents check", f"{reference} has Orders {orders} and Invoices {invoices}"
                )
        if not orders:
            log.info("No document has the reference %s: a fresh start", reference)
            return Existing.FRESH
        self.order_no = orders[0]
        if not invoices:
            log.info("%s exists without an Invoice: the run resumes at the Invoice", orders[0])
            return Existing.ORDER_ONLY
        self.invoice_no = invoices[0]
        log.info("%s and %s exist: the run only checks them", orders[0], invoices[0])
        return Existing.DONE

    def order_header(self) -> str:
        """Open a New Order, keep its proposed No., and fill date, reference and Net."""
        with self.step("Order header"):
            number = self.screens.new_order()
            # Read before anything is typed, so nothing is saved in another currency.
            if problem := self.currency_problem(NEW_ORDER):
                try:
                    # Closed while untouched, so a rerun finds one New Order, not two.
                    self.screens.close_editor(NEW_ORDER)
                except UIFailed as error:
                    self.warn(f"the New Order stays open: {error}")
                raise ManualReview("Order header", problem)
            self.screens.fill_order_header(self.order.order_date, self.order.reference)
            expected = {
                "No.": number,
                "Date": fakturama_date(self.order.order_date),
                "Cust.Ref.": self.order.reference,
                **HEADER_MODES,
            }
            header = self.screens.read_document(NEW_ORDER)
            if wrong := {
                field: shown for field, shown in header.items() if shown != expected[field]
            }:
                raise StepFailed("Order header", f"the header shows {wrong}, expected {expected}")
        return number

    def currency_problem(self, title: str) -> str | None:
        """Why the workspace's currency, as the document named title shows it, does not fit
        the image; None if it is the image's currency."""
        try:
            workspace = self.screens.read_currency(title)
        except NumberFormat as error:
            return (
                f"{error}: set File > Preferences > General > Currency locale to an "
                "English-format locale, such as Ireland for EUR"
            )
        if workspace != self.order.currency:
            return f"the image is in {self.order.currency}, the Fakturama workspace in {workspace}"
        return None

    def debtor(self) -> None:
        """Select the image's Debtor in the Order: one exact match is used, anything else stops."""
        order = self.order
        wanted = {
            "Company": order.company,
            "First Name": order.first_name,
            "Name": order.last_name,
            "ZIP": order.billing.zip,
            "City": order.billing.city,
        }
        with self.step("Debtor"):
            rows = self.screens.search_addresses(order.company)
            index = match_exact(rows, wanted, DEBTOR_KEY, "Debtor")
            created = index is None
            if created:
                log.info("No Debtor matches %s: creating it", order.company)
                self.screens.cancel_selector()
                self.create_debtor()
                # Finding the new Debtor in the selector proves it was saved.
                rows = self.screens.search_addresses(order.company)
                index = match_exact(rows, wanted, DEBTOR_KEY, "Debtor")
                if index is None:
                    raise StepFailed("Debtor", "the saved Debtor is not in the address selector")
            log.info("Selecting the Debtor %s", rows[index]["Company"])
            self.screens.pick_address(index, rows[index])
            # On a Debtor the bot just made, a difference is its own failure, not a near match.
            self.check_addresses(NEW_ORDER, "Debtor", StepFailed if created else ManualReview)

    def create_debtor(self) -> None:
        """Save the image's customer as a Debtor, creating its payment method first if missing."""
        method = self.order.payment_method
        self.payment_method()
        # Opened after the method exists: an open Debtor editor never offers a method saved
        # after it opened (smoke test). The combo lists each method's Description.
        self.screens.open_new_debtor()
        offered = self.screens.debtor_payment_methods().count(method)
        if offered > 1:
            # Another method with this Description: a person decides which one (brief 2.10.2).
            raise ManualReview("Debtor", f"{offered} payment methods are {method!r}")
        if offered == 0:
            raise StepFailed("Debtor", f"payment method {method!r} exists but is not offered")
        expected = debtor_fields(self.order)
        try:
            self.screens.fill_debtor(self.order)
            if problem := debtor_problem(self.screens.read_debtor(), expected, "before Save"):
                raise StepFailed("Debtor", problem)
            title = self.screens.save_debtor()
        except DuplicateContact as warning:
            # Another contact with the same person and street: maybe the same customer.
            raise ManualReview("Debtor", f"Fakturama warns: {warning}") from warning
        shown = self.screens.read_debtor(title)
        if shown[EMAIL] == "" and expected[EMAIL]:
            self.warn(f"Fakturama dropped the e-mail {expected[EMAIL]!r} on Save")
            shown[EMAIL] = expected[EMAIL]
        if problem := debtor_problem(shown, expected, "after Save"):
            raise StepFailed("Debtor", problem)
        self.screens.close_editor(title)

    def payment_method(self) -> None:
        """Find the image's payment method in the terms of payment list (brief 2.10.1-2.10.2).

        One method with the name and what the bot would create is reused; one with another
        Description, code or terms, or several, stop for review; none is created.
        """
        method = self.order.payment_method
        expected = {"Description": method, "Code": PAYMENT_CODES[method], **PAYMENT_TERMS}
        found = self.screens.find_payment_methods(method)
        if len(found) > 1:
            raise ManualReview("Debtor", f"{len(found)} payment methods are named {method!r}")
        if not found:
            log.info("Payment method %s does not exist: creating it", method)
            self.screens.create_payment_method(method, PAYMENT_CODES[method])
            return
        if wrong := {
            field: found[0][field] for field in expected if found[0][field] != expected[field]
        }:
            raise ManualReview(
                "Debtor",
                f"payment method {method!r} shows {wrong}, the bot would create {expected}",
            )
        log.info("Payment method %s exists: reusing it", method)

    def lines(self) -> None:
        """Add the image's lines in order, each checked as it is made, then check the totals."""
        order = self.order
        for index, item in enumerate(order.items):
            self.product(item)
            name = f"Line {index + 1}"
            with self.step(name):
                self.screens.add_product(item.sku)
                if wrong := line_differences(self.screens.set_line(index, item), item):
                    raise StepFailed(name, f"{item.sku} shows {wrong}")
        with self.step("Order totals"):
            if order.order_discount_pct:
                self.screens.set_order_discount(NEW_ORDER, order.order_discount_pct)
            if order.shipping_net:
                self.screens.set_shipping(NEW_ORDER, order.shipping_net)
            self.check_items(NEW_ORDER, "Order totals", StepFailed)

    def product(self, item: Item) -> None:
        """Make sure one product with the line's SKU exists: reuse it, or create it (VAT first).

        A reused product with another VAT stops for review; another price is only a warning,
        because the line gets the image's price.
        """
        name = f"Product {item.sku}"
        with self.step(name):
            if products := self.screens.find_products(item.sku):
                log.info("%s exists: reusing it", item.sku)
                self.check_product(products, item, created=False)
                return
            log.info("%s does not exist: creating it", item.sku)
        # The VAT is its own step, with its own screenshot.
        vat = self.vat(item.vat_pct)
        with self.step(f"Create product {item.sku}"):
            gross = gross_price(item.unit_net, item.vat_pct)
            self.screens.create_product(item.sku, item.description, gross, vat)
            # A saved product that is not found again stops for review (brief 3.12).
            if not (products := self.screens.find_products(item.sku)):
                raise ManualReview(name, "the saved product is not in the Products list")
            self.check_product(products, item, created=True)

    def check_product(self, products: list[dict[str, str]], item: Item, created: bool) -> None:
        """The one product with the SKU has the image's VAT and, if the bot made it, price.

        The line shows the product's name, so a reused product with another name is a warning.
        """
        name = f"Product {item.sku}"
        gross = gross_price(item.unit_net, item.vat_pct)
        # On a product the bot just made, a difference is its own failure.
        stop = StepFailed if created else ManualReview
        if len(products) > 1:
            raise stop(name, f"{len(products)} products have the Item No. {item.sku}")
        product = products[0]
        vat = parse_vat(product["VAT"])
        if vat.rate != item.vat_pct or vat.code != STANDARD_CODE:
            raise stop(name, f"the product has the VAT {vat.name!r} ({vat.rate}%, {vat.code})")
        if not created and product["Name"] != item.description:
            self.warn(
                f"product {item.sku} is reused with the name {product['Name']!r}; "
                f"the image says {item.description!r}"
            )
        if (price := parse_money(product["Price"])) != gross:
            if created:
                raise StepFailed(name, f"the saved product has the price {price}")
            self.warn(
                f"{item.sku} costs {price} gross in Fakturama, not {gross}; the line gets "
                f"the image's net price {item.unit_net}"
            )

    def vat(self, rate: Decimal) -> str:
        """Find or create the VAT for a rate and return its Description, which the product
        editor's VAT combo lists. One VAT with the name, the rate and code S is used."""
        name = vat_name(rate)
        with self.step("VAT"):
            vats = self.screens.find_vats(name)
            created = not vats
            log.info(
                "%s %s", name, "does not exist: creating it" if created else "exists: reusing it"
            )
            if created:
                self.screens.create_vat(name, rate)
                vats = self.screens.find_vats(name)
                # Not found again: a review, as for a product (brief 3.12).
                if not vats:
                    raise ManualReview("VAT", f"the saved VAT {name!r} is not in the VATs list")
            # On a VAT the bot just made, a difference is its own failure.
            stop = StepFailed if created else ManualReview
            if len(vats) > 1:
                raise stop("VAT", f"{len(vats)} VATs are named {name!r}")
            vat = vats[0]
            if Decimal(vat["Value"]) * 100 != rate or vat["Code"] != STANDARD_RATE:
                raise stop(
                    "VAT", f"{name!r} has the value {vat['Value']} and the code {vat['Code']!r}"
                )
        return vat["Description"]

    def save_order(self) -> None:
        """Save the Order once; Documents must then list it, and no Invoice, for the reference."""
        with self.step("Save Order"):
            # No sign of a save stops the run: a second Save could make a second Order, and a
            # rerun finds in Documents what happened.
            number = self.screens.save(NEW_ORDER)
            if number != self.proposed_no:
                raise StepFailed("Save Order", f"saved as {number}, not {self.proposed_no}")
            self.order_no = number
            self.check_listed("Save Order", StepFailed)

    def invoice(self) -> None:
        """Make the Invoice from the saved Order, check what it copied, pay it, save it once."""
        order = self.order
        with self.step("Invoice"):
            try:
                self.screens.create_invoice(self.order_no)
            except FollowUpExists as warning:
                raise ManualReview("Invoice", f"Fakturama warns: {warning}") from warning
            # The Invoice copies the order discount but not the shipping (probe).
            if order.shipping_net:
                self.screens.set_shipping(NEW_INVOICE, order.shipping_net)
            self.check_document(NEW_INVOICE, "Invoice", StepFailed)
            # The Invoice takes the Debtor's payment method; a reused Debtor may have another.
            # The Invoice gets the image's method (brief 5.2), set before paid is ticked.
            shown = self.screens.read_document(NEW_INVOICE)["Payment"]
            if shown != order.payment_method:
                self.warn(
                    f"the Debtor pays by {shown!r}; the Invoice is set to the image's "
                    f"{order.payment_method!r}"
                )
                try:
                    self.screens.set_payment(NEW_INVOICE, order.payment_method)
                except NotOffered as error:
                    raise ManualReview(
                        "Invoice", f"the Invoice cannot take {order.payment_method!r}: {error}"
                    ) from error
            if order.paid:
                self.screens.set_paid(NEW_INVOICE, order.payment_date, order.gross_total)
            self.check_paid(NEW_INVOICE, "Invoice", StepFailed)
            self.invoice_no = self.screens.save(NEW_INVOICE)
            # Read back after Save too: a field Fakturama rejects is empty only then.
            self.check_paid(self.invoice_no, "Invoice", StepFailed)
            # The saved Invoice, before Documents is shown for the last check.
            self.screenshot(f"Invoice {self.invoice_no}")
            self.check_listed("Invoice", StepFailed)

    # The checks below read what Fakturama shows; compare.py says how it differs from the image.

    def check_document(self, title: str, step: str, stop: type[RunStopped]) -> None:
        """The Order or Invoice named title shows the image: header, addresses, lines, totals."""
        # An Order found in Documents is checked before its Invoice is made.
        if problem := self.currency_problem(title):
            raise ManualReview(step, problem)
        if problem := header_problem(title, self.screens.read_document(title), self.order):
            raise stop(step, problem)
        self.check_addresses(title, step, stop)
        self.check_items(title, step, stop)

    def check_addresses(self, title: str, step: str, stop: type[RunStopped]) -> None:
        if problem := addresses_problem(title, self.screens.order_addresses(title), self.order):
            raise stop(step, problem)
        # The same for every document of the run, so the report lists it once.
        for warning in lost_names(self.order):
            if warning not in self.warnings:
                self.warn(warning)

    def check_items(self, title: str, step: str, stop: type[RunStopped]) -> None:
        if problem := lines_problem(self.screens.read_lines(title), self.order):
            raise stop(step, problem)
        if problem := totals_problem(self.screens.read_totals(title), self.order):
            raise stop(step, problem)

    def check_paid(self, title: str, step: str, stop: type[RunStopped]) -> None:
        if problem := paid_problem(title, self.screens.read_document(title), self.order):
            raise stop(step, problem)

    def check_listed(
        self,
        step: str,
        stop: type[RunStopped],
        found: dict[str, list[dict[str, str]]] | None = None,
    ) -> None:
        """found is the rows of an earlier search; without it Documents is searched again."""
        if found is None:
            # The newest document's list stays on screen for the step's screenshot.
            show = "Invoices" if self.invoice_no else "Orders"
            found = self.screens.find_documents(self.order.reference, show)
        if problem := listed_problem(found, self.order, self.order_no, self.invoice_no):
            raise stop(step, problem)
