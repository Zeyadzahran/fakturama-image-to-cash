"""Draw samples/shipping_order.png: an order like the brief's sample, with an order discount
and shipping, to test that path. Run on Windows: uv run python scripts/draw_shipping_sample.py"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = Path("C:/Windows/Fonts")
NAVY, BLUE, GREY, LINE, PANEL = "#122b45", "#2f78b7", "#5b6675", "#c9d3de", "#eaf0f6"
WIDTH, MARGIN = 1490, 94


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / ("segoeuib.ttf" if bold else "segoeui.ttf")), size)


def panel(draw: ImageDraw.ImageDraw, top: int, height: int, fill: str = PANEL) -> None:
    draw.rounded_rectangle((MARGIN, top, WIDTH - MARGIN, top + height), 12, fill, LINE, 2)


def fields(draw, top: int, columns: list[tuple[int, str, str]], bold: bool = False) -> None:
    """Label above value, one column per (x, label, value)."""
    for x, label, value in columns:
        draw.text((x, top), label, GREY, font(17, True))
        draw.text((x, top + 30), value, NAVY, font(26, bold))


def main() -> None:
    image = Image.new("RGB", (WIDTH, 2110), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, WIDTH, 112), NAVY)
    draw.text((MARGIN, 38), "TJM Labs  |  Automation Assessment", "white", font(26, True))
    draw.text((1180, 42), "SYNTHETIC TEST DATA", "#c9d3de", font(19, True))
    draw.text((MARGIN, 160), "SALES ORDER INPUT", NAVY, font(56, True))
    draw.rounded_rectangle((1234, 160, 1396, 208), 24, "#e3f3ea", "#7fbf98", 2)
    draw.text((1288, 170), "PAID", "#1e6b3c", font(22, True))

    draw.text((MARGIN, 290), "ORDER", BLUE, font(23, True))
    panel(draw, 322, 148)
    fields(
        draw,
        352,
        [
            (122, "EXTERNAL REFERENCE", "WEB-2026-0802-B04"),
            (484, "ORDER DATE", "2026-08-02"),
            (800, "CUSTOMER ID", "CUST-1007"),
            (1080, "CURRENCY", "EUR"),
        ],
        bold=True,
    )

    draw.text((MARGIN, 512), "CUSTOMER AND CONTACT", BLUE, font(23, True))
    panel(draw, 545, 222, "white")
    fields(
        draw,
        575,
        [(122, "COMPANY", "Northstar Office GmbH"), (782, "CONTACT NAME", "Marta Klein")],
        bold=True,
    )
    fields(
        draw,
        660,
        [(122, "CUSTOMER ALIAS", "NORTHSTAR-BERLIN"), (782, "EMAIL", "marta.klein@example.test")],
    )
    draw.text((1110, 660), "PHONE", GREY, font(17, True))
    draw.text((1110, 690), "+49 30 5550 1420", NAVY, font(26))

    draw.text((MARGIN, 810), "ADDRESSES", BLUE, font(23, True))
    panel(draw, 843, 268, "white")
    for x, label, lines in [
        (122, "BILLING ADDRESS", ["Northstar Office GmbH", "Friedrichstrasse 88", "10117 Berlin"]),
        (
            782,
            "DELIVERY ADDRESS",
            ["Northstar Office Warehouse", "Beusselstrasse 44", "10553 Berlin"],
        ),
    ]:
        draw.text((x, 875), label, GREY, font(17, True))
        for number, text in enumerate([*lines, "Germany"]):
            draw.text((x, 915 + number * 35), text, NAVY, font(24))

    draw.text((MARGIN, 1154), "PAYMENT", BLUE, font(23, True))
    panel(draw, 1187, 140)
    fields(
        draw,
        1214,
        [
            (122, "PAYMENT METHOD", "Bank Transfer"),
            (666, "PAID STATUS", "PAID"),
            (987, "PAYMENT DATE", "2026-08-05"),
        ],
        bold=True,
    )

    draw.text((MARGIN, 1368), "ITEMS", BLUE, font(23, True))
    columns = [
        (94, "#"),
        (145, "SKU"),
        (340, "Description"),
        (722, "Qty"),
        (792, "Unit"),
        (876, "Unit net (EUR)"),
        (1025, "Disc."),
        (1132, "VAT"),
        (1216, "Line net (EUR)"),
    ]
    rows = [
        ["1", "MAT-DESK-02", "Anti-Fatigue Desk Mat", "3", "pcs", "40.00", "0%", "19%", "120.00"],
        ["2", "LMP-LED-03", "LED Desk Lamp", "4", "pcs", "55.00", "0%", "19%", "220.00"],
    ]
    draw.rectangle((94, 1402, 1396, 1460), NAVY)
    edges = [x for x, _ in columns] + [1396]
    for (x, title), right in zip(columns, edges[1:], strict=True):
        draw.text(((x + right) / 2, 1431), title, "white", font(18, True), "mm")
    for number, row in enumerate(rows):
        top = 1460 + number * 80
        draw.rectangle((94, top, 1396, top + 80), "white" if number % 2 == 0 else "#f6f8fb", LINE)
        for (x, _), right, text in zip(columns, edges[1:], row, strict=True):
            anchor_x = x + 12 if x in (340,) else (x + right) / 2
            bold = x in (145, 1216)
            draw.text((anchor_x, top + 40), text, NAVY, font(21, bold), "lm" if x == 340 else "mm")
    for x in edges:
        draw.line((x, 1402, x, 1620), LINE, 2)

    panel(draw, 1660, 280, "#f2f6fa")
    totals = [("NET TOTAL", "EUR 340.00"), ("ORDER DISCOUNT", "5%"), ("SHIPPING", "EUR 12.90")]
    final = [("VAT TOTAL", "EUR 63.82"), ("GROSS TOTAL", "EUR 399.72")]
    for row, items in enumerate([totals, final]):
        width = (WIDTH - 2 * MARGIN) / len(items)
        for number, (label, value) in enumerate(items):
            centre = MARGIN + width * (number + 0.5)
            top = 1690 + row * 130
            colour = BLUE if label == "GROSS TOTAL" else GREY
            draw.text((centre, top), label, colour, font(18, True), "mt")
            draw.text((centre, top + 42), value, NAVY, font(30, True), "mt")

    draw.line((MARGIN, 1980, WIDTH - MARGIN, 1980), LINE, 2)
    footer = "All data is synthetic  |  Prices are net  |  Dates: YYYY-MM-DD  |  Currency: EUR"
    draw.text((MARGIN, 2000), footer, GREY, font(17))
    draw.text((WIDTH - MARGIN, 2000), "WEB-2026-0802-B04", GREY, font(17), "ra")
    image.save(Path(__file__).parent.parent / "samples" / "shipping_order.png")


if __name__ == "__main__":
    main()
