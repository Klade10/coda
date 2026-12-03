"""Draw Coda's app icon (an .iconset for iconutil) and the .dmg background.

Build-time only (needs Pillow). Uses the bundled Fraunces/Inter fonts and the
design's tokens: ivory paper, ink, one plum accent. No shadows or gradients.

    python scripts/make_art.py build/art
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "coda" / "web" / "fonts"
PAPER, INK, MUTED, RULE, BAR, PLUM = "#FBF8F2", "#2B2330", "#6E6470", "#E4DCCF", "#D9CFC0", "#7B3F61"


def font(name: str, size: int, axes: dict) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONTS / name), size)
    try:
        f.set_variation_by_axes([axes.get(a["name"].lower() if isinstance(a["name"], str) else
                                          a["name"].decode().lower(), a["default"])
                                 for a in f.get_variation_axes()])
    except Exception:
        pass
    return f


def serif_italic(size: int, weight: int = 340, opsz: int = 144) -> ImageFont.FreeTypeFont:
    # Fraunces axes: Optical size, Weight, Softness, Wonky
    return font("Fraunces-Italic.ttf", size,
                {"optical size": opsz, "weight": weight, "softness": 0, "wonky": 1})


def sans(size: int, weight: int = 450) -> ImageFont.FreeTypeFont:
    return font("Inter.ttf", size, {"optical size": 14, "weight": weight})


def bars(levels_count: int):
    """The landing page's loudness curve, as heights 0..1."""
    out = []
    for i in range(levels_count):
        t = i / levels_count
        e = (0.35 + 0.25 * math.sin(t * 9) + 0.45 * math.exp(-((t - 0.43) / 0.09) ** 2)
             + 0.2 * math.exp(-((t - 0.78) / 0.07) ** 2))
        h = max(6, min(100, round((e + 0.1 * math.sin(i * 2.7)) * 90)))
        out.append(0.05 if (t < 0.03 or t > 0.97) else h / 100)
    return out


def icon(size: int = 1024) -> Image.Image:
    """macOS-style tile: ivory rounded square, plum italic C, a row of loudness bars."""
    s = size / 1024
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad, radius = 100 * s, 185 * s
    d.rounded_rectangle([pad, pad, size - pad, size - pad], radius=radius, fill=PAPER,
                        outline=RULE, width=max(1, round(4 * s)))
    f = serif_italic(round(600 * s), 330)
    box = d.textbbox((0, 0), "C", font=f)
    w, h = box[2] - box[0], box[3] - box[1]
    d.text(((size - w) / 2 - box[0] - 10 * s, 215 * s - box[1]), "C", font=f, fill=PLUM)
    n, left, right, base, tall = 28, 230 * s, size - 230 * s, 790 * s, 110 * s
    step = (right - left) / n
    lv = bars(n)
    for i, h_ in enumerate(lv):
        x = left + i * step
        colour = PLUM if 10 <= i < 15 else BAR
        d.rectangle([x, base - tall * h_, x + step * 0.62, base], fill=colour)
    d.line([left, base + 2 * s, right, base + 2 * s], fill=RULE, width=max(1, round(3 * s)))
    return img


def iconset(out: Path) -> Path:
    folder = out / "Coda.iconset"
    folder.mkdir(parents=True, exist_ok=True)
    master = icon(1024)
    for pt in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            px = pt * scale
            name = f"icon_{pt}x{pt}{'@2x' if scale == 2 else ''}.png"
            master.resize((px, px), Image.LANCZOS).save(folder / name)
    master.save(out / "icon-1024.png")
    return folder


def background(out: Path, scale: int = 2) -> Path:
    """660×400 pt window: app at (165,190), Applications at (495,190)."""
    W, H = 660 * scale, 400 * scale
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    s = scale
    label = sans(11 * s, 450)
    d.text((32 * s, 26 * s), "VOL. 1 — AN EDITION FOR IPHONE", font=label, fill=MUTED,
           spacing=0)
    d.line([32 * s, 50 * s, W - 32 * s, 50 * s], fill=INK, width=s)
    title = serif_italic(30 * s, 330, opsz=48)
    d.text((W - 32 * s, 18 * s), "Coda", font=title, fill=PLUM, anchor="ra")
    # arrow between the two icons
    y, x0, x1 = 190 * s, 245 * s, 415 * s
    d.line([x0, y, x1, y], fill=PLUM, width=2 * s)
    d.polygon([(x1 + 12 * s, y), (x1 - 2 * s, y - 8 * s), (x1 - 2 * s, y + 8 * s)], fill=PLUM)
    cap = serif_italic(19 * s, 380, opsz=24)
    d.text((W / 2, 300 * s), "Drag Coda to Applications", font=cap, fill=INK, anchor="ma")
    d.line([32 * s, 344 * s, W - 32 * s, 344 * s], fill=RULE, width=s)
    small = sans(11 * s, 420)
    d.text((W / 2, 356 * s),
           "First launch: System Settings › Privacy & Security › Open Anyway",
           font=small, fill=MUTED, anchor="ma")
    path = out / "dmg-background.png"
    img.save(path, dpi=(72 * scale, 72 * scale))
    return path


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "build" / "art")
    out.mkdir(parents=True, exist_ok=True)
    print(iconset(out))
    print(background(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
