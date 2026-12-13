#!/usr/bin/env python3
"""Turn the Oni OS logo (SVG) into a fastfetch ASCII logo with half-block characters.

    python3 tools/make-ascii-logo.py [columns]

$1 = crimson (face), $2 = gold (horns, eyes, mark), $3 = ivory (fangs). Dark parts stay empty,
so the terminal background shows through.
"""
import os
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SVG = os.path.join(ROOT, "desktop", "system", "usr", "share", "icons", "hicolor", "scalable", "apps", "oni.svg")
OUT = os.path.join(ROOT, "desktop", "system", "usr", "share", "fastfetch", "logos", "oni.txt")
COLS = int(sys.argv[1]) if len(sys.argv) > 1 else 30

with tempfile.NamedTemporaryFile(suffix=".png") as t:
    subprocess.run(["rsvg-convert", "-w", str(COLS * 8), SVG, "-o", t.name], check=True)
    big = Image.open(t.name).convert("RGBA")
# a text cell is about twice as tall as wide, so COLS x COLS pixels -> COLS columns x COLS/2 rows
img = big.resize((COLS, COLS), Image.LANCZOS)


def cls(p):
    r, g, b, a = p
    if a < 110:
        return None
    if r < 90 and g < 60:          # dark brows / mouth: leave empty
        return None
    if r > 235 and g > 215:        # ivory fangs
        return 3
    if g > 150:                    # gold horns, eyes, forehead mark
        return 2
    return 1                       # crimson face


px = [[cls(img.getpixel((x, y))) for x in range(COLS)] for y in range(COLS)]
# ivory above the mouth is the base of a horn, not a fang
px = [[2 if c == 3 and y < COLS * 0.55 else c for c in row] for y, row in enumerate(px)]
# below the eyes, anything light is a fang
px = [[3 if c == 2 and y > COLS * 0.66 else c for c in row] for y, row in enumerate(px)]
lines = []
for y in range(0, COLS, 2):
    line, cur = "", None
    for x in range(COLS):
        top, bot = px[y][x], px[y + 1][x] if y + 1 < COLS else None
        if top and bot:
            ch, c = ("█", top) if top == bot else ("▀", top)  # mixed colours: show the top one
        elif top:
            ch, c = "▀", top
        elif bot:
            ch, c = "▄", bot
        else:
            ch, c = " ", cur
        if c != cur and ch != " ":
            line += f"${c}"
            cur = c
        line += ch
    lines.append(line.rstrip())
while lines and not lines[-1].strip():
    lines.pop()
with open(OUT, "w") as f:
    f.write("\n".join(lines) + "\n")
print(OUT)
