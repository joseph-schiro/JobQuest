"""Generate installer artwork and app metadata into installer/assets/. Prints the app version.

    python installer/make_assets.py

Everything is drawn from JobQuest's shield emblem (jobquest/branding.py), in the sizes Inno Setup
picks from for each display scaling level, so the wizard stays crisp on high-DPI screens.
"""

from __future__ import annotations

import random
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = Path(__file__).resolve().parent / "assets"
sys.path.insert(0, str(ROOT))

from jobquest.branding import GOLD, shield  # noqa: E402  (after sys.path tweak)

# Inno Setup's image areas at 100/125/150/200/250% scaling (see WizardImageFile etc. in its help).
PANEL_SIZES = [(202, 386), (269, 515), (336, 643), (430, 824), (534, 1022)]
BADGE_SIZES = [58, 77, 97, 124, 159]
BACK_SIZES = [(596, 432), (796, 576), (994, 720), (1272, 922), (1630, 1148)]
ICON_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]

TOP, MID, BOTTOM = (58, 42, 110), (27, 19, 54), (14, 11, 26)
LAVENDER = (196, 186, 236)


def version() -> str:
    text = (ROOT / "jobquest" / "config.py").read_text(encoding="utf-8")
    match = re.search(r'^VERSION = "([^"]+)"', text, re.MULTILINE)
    if not match:
        raise SystemExit("VERSION not found in jobquest/config.py")
    return match.group(1)


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = ["constanb.ttf", "georgiab.ttf"] if bold else ["segoeui.ttf", "georgia.ttf"]
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def gradient(w: int, h: int, stops: list[tuple[float, tuple[int, int, int]]]) -> Image.Image:
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        for (t0, c0), (t1, c1) in zip(stops, stops[1:], strict=False):
            if t0 <= t <= t1:
                k = (t - t0) / max(1e-6, t1 - t0)
                d.line([(0, y), (w, y)], fill=tuple(round(a + (b - a) * k) for a, b in zip(c0, c1, strict=True)))
                break
    return img


def glow(img: Image.Image, center: tuple[float, float], radius: float, color: tuple[int, int, int], strength: int) -> None:
    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    cx, cy = center[0] * w, center[1] * h
    ImageDraw.Draw(mask).ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=strength)
    mask = mask.filter(ImageFilter.GaussianBlur(radius * 0.6))
    img.paste(Image.new("RGB", (w, h), color), (0, 0), mask)


def stars(img: Image.Image, count: int, seed: int, max_alpha: int) -> None:
    rng = random.Random(seed)
    w, h = img.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    scale = w / 300
    for _ in range(count):
        x, y = rng.random() * w, rng.random() * h
        r = rng.uniform(0.5, 1.5) * max(1, scale)
        tint = rng.choice([(255, 255, 255), LAVENDER, GOLD])
        d.ellipse([x - r, y - r, x + r, y + r], fill=(*tint, rng.randint(max_alpha // 4, max_alpha)))
    img.paste(layer, (0, 0), layer)


def centered(d: ImageDraw.ImageDraw, w: int, y: float, text: str, fnt, fill) -> float:  # type: ignore[no-untyped-def]
    box = d.textbbox((0, 0), text, font=fnt)
    d.text(((w - (box[2] - box[0])) / 2 - box[0], y), text, font=fnt, fill=fill)
    return y + (box[3] - box[1])


def panel(w: int, h: int) -> Image.Image:
    """Left-hand art on the Welcome and Finished pages."""
    img = gradient(w, h, [(0, TOP), (0.55, MID), (1, BOTTOM)])
    glow(img, (0.5, 0.3), w * 0.42, (120, 86, 20), 150)
    stars(img, int(w * h / 900), seed=7, max_alpha=190)
    d = ImageDraw.Draw(img)
    size = round(w * 0.56)
    emblem = shield(size * 4).resize((size, size), Image.LANCZOS)  # draw big, shrink: smooth edges
    img.paste(emblem, (round((w - size) / 2), round(h * 0.14)), emblem)
    y = h * 0.14 + size + h * 0.03
    y = centered(d, w, y, "JobQuest", font(round(w * 0.15)), GOLD) + h * 0.035
    line_w, line_y = w * 0.34, y + h * 0.01
    d.line([(w / 2 - line_w / 2, line_y), (w / 2 + line_w / 2, line_y)], fill=(*GOLD, 255), width=max(1, round(w / 200)))
    r = w * 0.018
    d.polygon([(w / 2, line_y - r), (w / 2 + r, line_y), (w / 2, line_y + r), (w / 2 - r, line_y)], fill=GOLD)
    y = line_y + h * 0.035
    tagline = font(round(w * 0.072), bold=False)
    y = centered(d, w, y, "Your job hunt,", tagline, LAVENDER) + h * 0.012
    centered(d, w, y, "as an adventure.", tagline, LAVENDER)
    return img


def background(w: int, h: int) -> Image.Image:
    """Quiet backdrop for the inner pages: dark enough for the wizard's light text to stay legible."""
    img = gradient(w, h, [(0, (24, 17, 46)), (1, (13, 10, 24))])
    glow(img, (0.92, 0.05), w * 0.35, (60, 40, 110), 120)
    stars(img, int(w * h / 4000), seed=11, max_alpha=90)
    return img


def badge(n: int) -> Image.Image:
    return shield(n * 4).resize((n, n), Image.LANCZOS)


def version_info(v: str) -> str:
    parts = (tuple(int(x) for x in re.findall(r"\d+", v)) + (0, 0, 0, 0))[:4]
    strings = {
        "CompanyName": "JobQuest",
        "FileDescription": "JobQuest",
        "FileVersion": v,
        "InternalName": "JobQuest",
        "OriginalFilename": "JobQuest.exe",
        "ProductName": "JobQuest",
        "ProductVersion": v,
    }
    table = ", ".join(f"StringStruct('{k}', '{val}')" for k, val in strings.items())
    return (
        "VSVersionInfo(\n"
        f"  ffi=FixedFileInfo(filevers={parts}, prodvers={parts}, mask=0x3f, flags=0x0, OS=0x40004,\n"
        "                    fileType=0x1, subtype=0x0, date=(0, 0)),\n"
        f"  kids=[StringFileInfo([StringTable('040904B0', [{table}])]),\n"
        "        VarFileInfo([VarStruct('Translation', [1033, 1200])])]\n"
        ")\n"
    )


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    v = version()
    shield(256).save(ASSETS / "jobquest.ico", sizes=[(s, s) for s in ICON_SIZES])
    for w, h in PANEL_SIZES:
        panel(w, h).save(ASSETS / f"panel-{w}x{h}.png")
    for n in BADGE_SIZES:
        badge(n).save(ASSETS / f"badge-{n}.png")
    for w, h in BACK_SIZES:
        background(w, h).save(ASSETS / f"back-{w}x{h}.png")
    (ASSETS / "version_info.txt").write_text(version_info(v), encoding="utf-8")
    print(v)


if __name__ == "__main__":
    main()
