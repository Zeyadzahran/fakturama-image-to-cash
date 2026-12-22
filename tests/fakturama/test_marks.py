from PIL import Image

from image_to_cash.fakturama.marks import RED, draw_marks


def test_no_marks_leaves_the_picture_as_it_is():
    image = Image.new("RGB", (200, 100), "white")

    assert draw_marks(image, []) is image


def test_each_mark_is_boxed_and_listed_under_the_picture():
    image = Image.new("RGB", (300, 200), "white")

    out = draw_marks(image, [((40, 60, 120, 90), "Cust.Ref."), ((150, 120, 250, 150), "Total")])

    assert out.width == 300 and out.height > 200
    assert out.getpixel((80, 60)) == RED  # the box's top edge
    assert out.getpixel((80, 75)) == (255, 255, 255)  # inside the box stays as it was
    legend = out.crop((0, 200, 300, out.height))
    assert RED in {color for _, color in legend.getcolors(maxcolors=10_000)}
