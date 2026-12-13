#!/usr/bin/env python3
# Draw the Enishi OS logo: 縁 (enishi, the bond of fate) inside an ensō brush circle.
# Needs Noto Serif CJK (SIL Open Font License); the glyph is turned into plain outlines.
import math, sys, random
from fontTools.ttLib import TTCollection
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.boundsPen import BoundsPen
FONT = "/usr/share/fonts/noto-cjk/NotoSerifCJK-Black.ttc"
coll = TTCollection(FONT)
font = next(f for f in coll.fonts if "JP" in f["name"].getDebugName(1))
cmap, gs = font.getBestCmap(), font.getGlyphSet()

def glyph_path(ch, box):            # fit glyph into a square of side box, centred at 64,64
    g = gs[cmap[ord(ch)]]
    bp = BoundsPen(gs); g.draw(bp); x0, y0, x1, y1 = bp.bounds
    s = box / max(x1 - x0, y1 - y0)
    pen = SVGPathPen(gs); g.draw(pen)
    tx = 64 - (x0 + x1) / 2 * s; ty = 64 + (y0 + y1) / 2 * s
    return f'<path transform="translate({tx:.2f} {ty:.2f}) scale({s:.5f} {-s:.5f})" d="{pen.getCommands()}"/>'

def enso(seed=7, R=51):           # one brush stroke: lands heavy, swells, then thins and breaks off
    rnd = random.Random(seed); n = 400
    a0, a1 = math.radians(-62), math.radians(-62 + 318)
    outer, inner = [], []
    wob = [rnd.uniform(-1, 1) for _ in range(4)]
    for i in range(n + 1):
        t = i / n; a = a0 + (a1 - a0) * t
        w = 6 + 13 * math.exp(-((t - 0.04) / 0.10) ** 2) + 7 * math.sin(math.pi * t) - 11 * max(0, t - 0.7) / 0.3
        w = max(w, 0.6) + 0.5 * math.sin(t * 90 + seed)
        r = R + 2.2 * sum(wob[k] * math.sin((k + 1) * a + 2 * k) for k in range(4)) / 4 - 3 * max(0, t - 0.85)
        outer.append((64 + (r + w / 2) * math.cos(a), 64 - (r + w / 2) * math.sin(a)))
        inner.append((64 + (r - w / 2) * math.cos(a), 64 - (r - w / 2) * math.sin(a)))
    pts = outer + inner[::-1]
    return "M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + " Z"

def logo(ch="縁", style="disc"):
    ring = '<path d="%s" fill="url(#r)"/>' % enso()
    if style == "disc":     # ink disc inside the brush circle: reads on light and dark backgrounds
        back, ink = '<circle cx="64" cy="64" r="44" fill="#1A1014"/>', "#FFF1DC"
    elif style == "ink":    # dark kanji, no disc (light backgrounds only)
        back, ink = "", "#1A1014"
    else:                   # ivory kanji, no disc (dark backgrounds only)
        back, ink = "", "#FFF1DC"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
<defs><linearGradient id="r" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#F5B841"/><stop offset=".55" stop-color="#E5383B"/><stop offset="1" stop-color="#B3122E"/></linearGradient></defs>
{back}{ring}
<g fill="{ink}">{glyph_path(ch, 54)}</g></svg>
'''

if __name__ == "__main__":
    # tools/make-logo.py [style] [out.svg]   (default: disc, the app icon)
    style = sys.argv[1] if len(sys.argv) > 1 else "disc"
    out = sys.argv[2] if len(sys.argv) > 2 else "desktop/system/usr/share/icons/hicolor/scalable/apps/enishi.svg"
    open(out, "w").write(logo(style=style))
