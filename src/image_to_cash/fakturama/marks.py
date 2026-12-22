"""Boxes on a screenshot around the fields a step read back, so a run's pictures show what
the bot checked."""

from PIL import Image, ImageDraw, ImageFont

Box = tuple[int, int, int, int]  # left, top, right, bottom, in screenshot pixels

RED = (220, 38, 38)
WHITE = (255, 255, 255)
LEGEND_COLUMNS = 3
LINE = 24


def draw_marks(image: Image.Image, marks: list[tuple[Box, str]]) -> Image.Image:
    """A copy of image with a numbered box around each mark, and a legend under it."""
    if not marks:
        return image
    font = ImageFont.load_default(size=16)
    rows = -(-len(marks) // LEGEND_COLUMNS)
    out = Image.new("RGB", (image.width, image.height + rows * LINE + 8), WHITE)
    out.paste(image, (0, 0))
    draw = ImageDraw.Draw(out)
    column = image.width // LEGEND_COLUMNS
    for number, (box, label) in enumerate(marks, 1):
        draw.rectangle(box, outline=RED, width=3)
        badge = (box[0], max(box[1] - LINE, 0))
        draw.rectangle((*badge, badge[0] + 28, badge[1] + LINE - 2), fill=RED)
        draw.text((badge[0] + 5, badge[1] + 2), str(number), fill=WHITE, font=font)
        row, col = divmod(number - 1, LEGEND_COLUMNS)
        draw.text(
            (col * column + 10, image.height + 4 + row * LINE),
            f"{number}. {label}",
            fill=RED,
            font=font,
        )
    return out
