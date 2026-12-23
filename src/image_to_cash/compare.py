"""What Fakturama shows, compared with the image.

No screens here: the flow reads Fakturama and passes the text in. Each *_problem function
says how the text differs from the image, or returns None; the flow decides the stop.
"""

from decimal import Decimal

from image_to_cash.fakturama.formats import (
    MAIN_ADDRESS,
    ROLES,
    SECOND_ADDRESS,
    address_matches,
    fakturama_date,
    fakturama_discount,
    fakturama_money,
    parse_discount,
    parse_document_date,
    parse_money,
    parse_vat,
)
from image_to_cash.order.model import Item, Order

# Fakturama's own words for the header the brief asks for: net prices, VAT added.
HEADER_MODES = {"Price mode": "Net", "VAT": "With VAT"}

# The State of an open Order and of a paid Invoice, as a Documents row holds it.
ORDER_OPEN = "COMMAND_ORDER_PENDING"
INVOICE_PAID = "COMMAND_CHECKED"

# The one Debtor field Fakturama may empty on Save without a word (it rejects .test addresses).
EMAIL = f"{MAIN_ADDRESS}: E-Mail"


def header_problem(title: str, shown: dict[str, str], order: Order) -> str | None:
    """The Order or Invoice named title has the image's reference, order date and modes."""
    # An Invoice's own Date is today; it keeps the Order's date as Order Date.
    date_field = "Order Date" if "Order Date" in shown else "Date"
    expected = {
        "Cust.Ref.": order.reference,
        date_field: fakturama_date(order.order_date),
        **HEADER_MODES,
    }
    if wrong := {field: shown[field] for field in expected if shown[field] != expected[field]}:
        return f"{title} shows {wrong}, expected {expected}"
    return None


def addresses_problem(title: str, shown: dict[str, str], order: Order) -> str | None:
    """Both address tabs of the Order or Invoice named title show the image's addresses."""
    person = f"{order.first_name} {order.last_name}"
    expected = {"Invoice addr.": order.billing, "Delivery addr.": order.delivery}
    if wrong := {
        tab: shown[tab]
        for tab, address in expected.items()
        if not address_matches(shown[tab], order.company, person, address)
    }:
        return f"the {title} addresses differ from the image: {wrong}"
    return None


def lost_names(order: Order) -> list[str]:
    """The image's address names the Order and Invoice do not show: their address tabs show
    the Debtor's one company instead (address_matches does not compare the name)."""
    return [
        f"the image's {kind} name {address.name!r} is not on the Order or Invoice: "
        f"they show the company {order.company!r}"
        for kind, address in (("billing", order.billing), ("delivery", order.delivery))
        if address.name != order.company
    ]


def lines_problem(lines: list[dict[str, str]], order: Order) -> str | None:
    """The Items lines are exactly the image's lines, in order."""
    if len(lines) != len(order.items):
        return f"{len(lines)} lines, the image has {len(order.items)}"
    for line, item in zip(lines, order.items, strict=True):
        if wrong := line_differences(line, item):
            return f"the line {line['Item No.']} shows {wrong} for {item.sku}"
    return None


def line_differences(line: dict[str, str], item: Item) -> dict[str, object]:
    """What an Items line, as copied, shows other than the image's line."""
    shown = {
        "Item No.": line["Item No."],
        "Qty.": Decimal(line["Qty."]),
        "U.Price": parse_money(line["U.Price"]),
        "Discount": parse_discount(line["Discount"]),
        "VAT": parse_vat(line["VAT"]).rate,
        "Price": parse_money(line["Price"]),
    }
    expected = {
        "Item No.": item.sku,
        "Qty.": item.quantity,
        "U.Price": item.unit_net,
        "Discount": item.discount_pct,
        "VAT": item.vat_pct,
        "Price": item.line_net,
    }
    return {column: shown[column] for column in shown if shown[column] != expected[column]}


def totals_problem(totals: dict[str, str], order: Order) -> str | None:
    """The totals are the image's net, order discount, shipping, VAT and gross total."""
    expected = {
        "Total Net": fakturama_money(order.net_total, order.currency),
        "Discount": fakturama_discount(order.order_discount_pct),
        "Shipping": fakturama_money(order.shipping_net, order.currency),
        "VAT": fakturama_money(order.vat_total, order.currency),
        "Total": fakturama_money(order.gross_total, order.currency),
    }
    if totals != expected:
        return f"the totals show {totals}, expected {expected}"
    return None


def paid_problem(title: str, shown: dict[str, str], order: Order) -> str | None:
    """The Invoice named title has the image's payment method and is paid on the image's
    date with its whole total, or left unpaid."""
    expected = {"Payment": order.payment_method, "paid": "no"}
    if order.paid:
        expected |= {
            "paid": "yes",
            "at": fakturama_date(order.payment_date),
            "Value": fakturama_money(order.gross_total, order.currency),
        }
    if wrong := {
        field: shown.get(field) for field in expected if shown.get(field) != expected[field]
    }:
        return f"{title} shows {wrong}, expected {expected}"
    return None


def listed_problem(
    found: dict[str, list[dict[str, str]]],
    order: Order,
    order_no: str | None,
    invoice_no: str | None,
) -> str | None:
    """Documents lists the Order, and the Invoice once there is one, for the reference:
    each once, with the image's total and state, and the Order with its date."""
    listed = {node: [row["Document"] for row in rows] for node, rows in found.items()}
    expected = {"Orders": [order_no], "Invoices": [invoice_no] if invoice_no else []}
    if listed != expected:
        return f"Documents lists {listed} for {order.reference}, expected {expected}"
    for row in found["Orders"] + found["Invoices"]:
        if parse_money(row["Total"]) != order.gross_total:
            return f"{row['Document']} has the total {row['Total']}"
    row = found["Orders"][0]
    if parse_document_date(row["Date"]) != order.order_date:
        return f"{row['Document']} has the date {row['Date']}"
    # The Order stays open after its Invoice too (brief).
    if row["State"] != ORDER_OPEN:
        return f"{row['Document']} has the state {row['State']}"
    # The Invoice row shows the image's paid state (brief 5.5).
    for row in found["Invoices"]:
        if (row["State"] == INVOICE_PAID) != order.paid:
            return f"{row['Document']} has the state {row['State']}"
    return None


def debtor_fields(order: Order) -> dict[str, str]:
    """What the Debtor editor must show for the image's customer, as read_debtor names it."""
    one_address = order.delivery == order.billing
    addresses = [(MAIN_ADDRESS, order.billing, ROLES if one_address else ROLES[:1])]
    if not one_address:
        addresses.append((SECOND_ADDRESS, order.delivery, ROLES[1:]))
    fields = {
        "Company": order.company,
        "First Name": order.first_name,
        "Last Name": order.last_name,
        EMAIL: order.email,
        f"{MAIN_ADDRESS}: Telephone": order.phone,
        "Alias name": order.alias,
        "Discount": "0%",
        "Payment": order.payment_method,
        "Net or Gross": "Net",
    }
    for name, address, roles in addresses:
        shown = {
            "additional name": "" if address.name == order.company else address.name,
            "Street": address.street,
            "ZIP": address.zip,
            "City": address.city,
            "Country": address.country,
            "address type": ",".join(roles),
        }
        fields |= {f"{name}: {field}": value for field, value in shown.items()}
    return fields


def debtor_problem(shown: dict[str, str], expected: dict[str, str], when: str) -> str | None:
    """The Debtor editor shows exactly the fields of debtor_fields, no more and no fewer."""
    fields = expected.keys() | shown.keys()
    if wrong := {
        field: shown.get(field) for field in fields if shown.get(field) != expected.get(field)
    }:
        return f"the Debtor shows {wrong} {when}; expected {expected}"
    return None
