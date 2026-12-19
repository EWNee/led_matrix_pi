"""Draw 64 x 64 RGB frames for the LED panel."""

from PIL import Image, ImageDraw

from protocol import PIXELS


WHITE = "#edfafb"
DIM = "#90aab6"
TELEMETRY_LABELS = ("CPU", "RAM", "GPU", "VRAM")


def fit_text(text, width=PIXELS - 4):
    text = " ".join(text.split())
    if bitmap_width(text) <= width:
        return text
    while bitmap_width(text.rstrip() + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def center(draw, text, y, scale=1, color=DIM, row_scale=None):
    x = (PIXELS - bitmap_width(text) * scale) // 2
    draw_bitmap_text(draw, text, x, y, scale, color, row_scale=row_scale)


def draw_clock_weather(now, weather, status):
    frame = Image.new("RGB", (PIXELS, PIXELS))
    draw = ImageDraw.Draw(frame)
    time = now.strftime("%I:%M").lstrip("0")
    center(draw, time, 5, 3, WHITE, row_scale=4)
    center(draw, f"{now:%p}  {now:%a %b} {now.day}", 29, 1, WHITE)
    draw.line((4, 38, 59, 38), fill="#28404b")

    if weather is None:
        center(draw, status, 49)
    else:
        temperature = degrees(weather.current) + "F"
        if weather.is_forecast:
            temperature = "FCST " + temperature
        center(draw, temperature, 42)
        center(draw, f"L {degrees(weather.low)}   H {degrees(weather.high)}", 49)
        center(draw, fit_text(weather.condition), 56)
    return frame


def degrees(value):
    if value is None:
        return "—°"
    return f"{value}°"


def draw_telemetry(readings, status=None):
    frame = Image.new("RGB", (PIXELS, PIXELS))
    draw = ImageDraw.Draw(frame)
    center(draw, "PC STATS", 3, 2, "#55e1c2")
    draw.line((4, 15, 59, 15), fill="#28404b")
    if status:
        center(draw, status, 32, color="#ffca65")
    else:
        for index, label in enumerate(TELEMETRY_LABELS):
            y = 21 + 11 * index
            value = readings[index]
            draw_bitmap_text(draw, label, 4, y, 1, DIM)
            draw_bitmap_text(draw, value, 60 - bitmap_width(value), y, 1, WHITE)
    return frame


def draw_image_prompt():
    frame = Image.new("RGB", (PIXELS, PIXELS))
    center(ImageDraw.Draw(frame), "UPLOAD IMAGE", 29)
    return frame


# Tom Thumb glyphs by Brian Swetland and Robey Pointer, used under CC0.
# https://okulo.org/2010/01/23/tiny-monospace-font.html
# Each number is one row of dots, with the leftmost dot in the highest bit.
GLYPHS = {
    "A": (2, 5, 7, 5, 5),
    "B": (6, 5, 6, 5, 6),
    "C": (3, 4, 4, 4, 3),
    "D": (6, 5, 5, 5, 6),
    "E": (7, 4, 7, 4, 7),
    "F": (7, 4, 7, 4, 4),
    "G": (3, 4, 7, 5, 3),
    "H": (5, 5, 7, 5, 5),
    "I": (7, 2, 2, 2, 7),
    "J": (1, 1, 1, 5, 2),
    "K": (5, 5, 6, 5, 5),
    "L": (4, 4, 4, 4, 7),
    "M": (5, 7, 7, 5, 5),
    "N": (5, 7, 7, 7, 5),
    "O": (2, 5, 5, 5, 2),
    "P": (6, 5, 6, 4, 4),
    "Q": (2, 5, 5, 7, 3),
    "R": (6, 5, 7, 6, 5),
    "S": (3, 4, 2, 1, 6),
    "T": (7, 2, 2, 2, 2),
    "U": (5, 5, 5, 5, 3),
    "V": (5, 5, 5, 2, 2),
    "W": (5, 5, 7, 7, 5),
    "X": (5, 5, 2, 5, 5),
    "Y": (5, 5, 2, 2, 2),
    "Z": (7, 1, 2, 4, 7),
    "0": (3, 5, 5, 5, 6),
    "1": (1, 3, 1, 1, 1),
    "2": (6, 1, 2, 4, 7),
    "3": (6, 1, 2, 1, 6),
    "4": (5, 5, 7, 1, 1),
    "5": (7, 4, 6, 1, 6),
    "6": (3, 4, 7, 5, 7),
    "7": (7, 1, 2, 4, 4),
    "8": (7, 5, 7, 5, 7),
    "9": (7, 5, 7, 1, 6),
    " ": (0, 0, 0, 0, 0),
    "%": (4, 1, 2, 4, 1),
    "!": (1, 1, 1, 0, 1),
    "&": (4, 10, 4, 11, 5),
    "#": (10, 31, 10, 31, 10),
    '"': (5, 5, 0, 0, 0),
    "_": (0, 0, 0, 0, 7),
    "'": (1, 1, 0, 0, 0),
    "(": (1, 2, 2, 2, 1),
    ")": (2, 1, 1, 1, 2),
    "+": (0, 2, 7, 2, 0),
    ",": (0, 0, 0, 1, 2),
    "-": (0, 0, 7, 0, 0),
    ".": (0, 0, 0, 0, 1),
    "/": (1, 1, 2, 4, 4),
    ":": (0, 1, 0, 1, 0),
    "?": (7, 1, 2, 0, 2),
    "°": (2, 5, 2, 0, 0),
    "—": (0, 0, 7, 0, 0),
    "…": (0, 0, 0, 0, 21),
}


def bitmap_glyphs(text):
    for char in text.upper():
        rows = GLYPHS.get(char, GLYPHS["?"])
        yield rows, max(rows).bit_length() or 2


def bitmap_width(text):
    return max(0, sum(width + 1 for _, width in bitmap_glyphs(text)) - 1)


def draw_bitmap_text(draw, text, x, y, scale, color, *, row_scale=None):
    if row_scale is None:
        row_scale = scale
    for rows, width in bitmap_glyphs(text):
        for row, bits in enumerate(rows):
            top = y + row * row_scale
            for column in range(width):
                if bits & (1 << (width - column - 1)):
                    left = x + column * scale
                    draw.rectangle((left, top, left + scale - 1, top + row_scale - 1), fill=color)
        x += (width + 1) * scale
