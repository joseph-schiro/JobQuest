"""JobQuest's emblem, drawn in code: the tray icon, the app icon and the installer artwork all use it.

Deliberately free of other jobquest imports so build tools can use it without loading the app.
"""

from __future__ import annotations

from PIL import Image, ImageDraw

GOLD = (250, 190, 60)
GOLD_DARK = (120, 70, 10)
INK = (42, 30, 72)


def shield(size: int = 64) -> Image.Image:
    """A gold shield with a 'J' on a transparent background."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 64
    outline = max(1, round(size / 64))
    d.polygon([(8 * s, 6 * s), (56 * s, 6 * s), (56 * s, 30 * s), (32 * s, 60 * s), (8 * s, 30 * s)],
              fill=GOLD, outline=GOLD_DARK, width=outline)  # fmt: skip
    d.polygon([(14 * s, 11 * s), (50 * s, 11 * s), (50 * s, 29 * s), (32 * s, 52 * s), (14 * s, 29 * s)], fill=INK)
    d.rectangle([34 * s, 17 * s, 40 * s, 36 * s], fill=GOLD)  # the J's stem…
    d.pieslice([22 * s, 28 * s, 40 * s, 44 * s], 0, 180, fill=GOLD)  # …and hook
    d.pieslice([28 * s, 30 * s, 34 * s, 38 * s], 0, 180, fill=INK)
    return img
