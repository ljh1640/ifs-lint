#!/usr/bin/env python3
"""Render the 3:2 project image used on the Devpost page (1200x800)."""
from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFont

FONT_DIR = "/usr/local/lib/python3.12/site-packages/matplotlib/mpl-data/fonts/ttf"
MONO = os.path.join(FONT_DIR, "DejaVuSansMono.ttf")
MONO_BOLD = os.path.join(FONT_DIR, "DejaVuSansMono-Bold.ttf")
SANS_BOLD = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")

W, H = 1200, 800
BG = "#0B0E14"
FG = "#E6EDF3"
DIM = "#7D8590"
GREEN = "#3FB950"
AMBER = "#E3B341"
BLUE = "#58A6FF"
PANEL = "#0F141C"
BAR = "#161B22"


def f(path, size):
    return ImageFont.truetype(path, size)


def main() -> int:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    # faint grid
    for x in range(0, W, 40):
        d.line([(x, 0), (x, H)], fill="#11161F")
    for y in range(0, H, 40):
        d.line([(0, y), (W, y)], fill="#11161F")

    d.text((72, 86), "ifs-lint", font=f(SANS_BOLD, 116), fill="#FFFFFF")
    d.text((76, 226), "QNX 8.0 mkifs buildfile linter", font=f(MONO, 30), fill=FG)
    d.text((76, 272), "and boot-time verifier", font=f(MONO, 30), fill=FG)
    d.text((76, 340), "31 rules  ·  88 tests  ·  SARIF for CI  ·  MIT",
           font=f(MONO_BOLD, 22), fill=GREEN)

    # terminal card
    d.rounded_rectangle([72, 404, W - 72, 716], radius=16, fill=PANEL,
                        outline="#222B38", width=1)
    d.rounded_rectangle([72, 404, W - 72, 448], radius=16, fill=BAR)
    d.rectangle([72, 436, W - 72, 448], fill=BAR)
    for i, colour in enumerate(("#FF6B6B", "#E3B341", "#3FB950")):
        d.ellipse([96 + i * 26, 419, 110 + i * 26, 433], fill=colour)
    d.text((196, 416), "ifs-lint — ~/bsp", font=f(MONO, 16), fill=DIM)

    mono = f(MONO, 21)
    rows = [
        [("$ ", GREEN), ("ifs-lint check buildfile", FG)],
        [("  ERROR ", "#FF6B6B"), ("IFSL016 :1  [image=0x80000] does not match", FG)],
        [("        ", FG), ("IMAGE_LOAD_ADDR = 0x200000 in the Makefile", FG)],
        [("   WARN ", AMBER), ("IFSL012 :47  startup script runs 'ksh', which", FG)],
        [("        ", FG), ("is not in this image", FG)],
        [],
        [("$ ", GREEN), ("ifs-lint manifest images/rpi5.build", FG)],
        [("prefix   proc/boot      nodes  345      bootable  yes", FG)],
    ]
    y = 476
    for row in rows:
        x = 104
        for text, colour in row:
            d.text((x, y), text, font=mono, fill=colour)
            x += d.textlength(text, font=mono)
        y += 30

    d.text((76, H - 58), "github.com/ljh1640/ifs-lint", font=f(MONO, 20), fill=DIM)
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "demo", "ifs-lint-thumbnail.png")
    img.save(out)
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
