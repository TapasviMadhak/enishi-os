#!/usr/bin/env python3
"""Turn the Enishi OS logo into a fastfetch ASCII logo made of half-block characters.

    python3 tools/make-ascii-logo.py [columns] [--preview out.png]

$1 = red (the brush circle), $2 = gold (where the circle starts), $3 = ivory (the kanji 縁).
The circle comes from the logo; the kanji is drawn again at its final pixel size without smoothing
(Noto Sans CJK JP Medium), because a scaled-down 縁 turns into a blob. The terminal background
shows through everywhere else.
"""
import os
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "desktop", "system", "usr", "share", "fastfetch", "logos", "enishi.txt")
args = [a for i, a in enumerate(sys.argv[1:], 1)
        if not a.startswith("--") and not sys.argv[i - 1].startswith("--")]
COLS = int(args[0]) if args else 36
KANJI_PX = int(sys.argv[sys.argv.index("--kanji") + 1]) if "--kanji" in sys.argv else 20
PREVIEW = sys.argv[sys.argv.index("--preview") + 1] if "--preview" in sys.argv else None
K = 12                                   # source pixels per logo pixel

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib.util
spec = importlib.util.spec_from_file_location("ml", os.path.join(ROOT, "tools", "make-logo.py"))
ml = importlib.util.module_from_spec(spec); spec.loader.exec_module(ml)
with tempfile.TemporaryDirectory() as d:
    svg = os.path.join(d, "l.svg"); png = os.path.join(d, "l.png")
    open(svg, "w").write(ml.logo(style="plain"))
    subprocess.run(["rsvg-convert", "-w", str(COLS * K), svg, "-o", png], check=True)
    big = Image.open(png).convert("RGBA")
W = big.size[0]


def cls(x, y):
    """Class of logo pixel (x, y): what covers most of its K x K block."""
    ivory = gold = red = 0
    for j in range(y * K, min((y + 1) * K, big.size[1])):
        for i in range(x * K, (x + 1) * K, 2):
            r, g, b, a = big.getpixel((i, j))
            if a < 128:
                continue
            if r > 235 and g > 215 and b > 180:
                ivory += 1
            elif g > 140:
                gold += 1
            else:
                red += 1
    n = K * K / 2
    if gold + red > 0.45 * n:
        return 2 if gold > red else 1
    return None


px = [[cls(x, y) for x in range(COLS)] for y in range(COLS)]

from PIL import ImageDraw, ImageFont
from fontTools.ttLib import TTCollection
CJK = "/usr/share/fonts/noto-cjk/NotoSansCJK-Medium.ttc"
idx = next(i for i, f in enumerate(TTCollection(CJK).fonts) if "JP" in f["name"].getDebugName(1))
glyph = Image.new("1", (COLS, COLS), 0)
d = ImageDraw.Draw(glyph); d.fontmode = "1"
d.text((COLS / 2 - 1, COLS / 2 - 1), "縁", font=ImageFont.truetype(CJK, KANJI_PX, index=idx), fill=1, anchor="mm")
for y in range(COLS):
    for x in range(COLS):
        if glyph.getpixel((x, y)):
            px[y][x] = 3
if PREVIEW:
    pal = {None: (18, 13, 16), 1: (229, 56, 59), 2: (245, 184, 65), 3: (255, 241, 220)}
    im = Image.new("RGB", (COLS, COLS))
    for y in range(COLS):
        for x in range(COLS):
            im.putpixel((x, y), pal[px[y][x]])
    im.resize((COLS * 10, COLS * 10), Image.NEAREST).save(PREVIEW)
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
