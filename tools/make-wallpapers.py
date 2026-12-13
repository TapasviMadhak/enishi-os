#!/usr/bin/env python3
"""Draw the Enishi OS wallpapers (original art, CC BY 4.0) into desktop/wallpapers/.

    python3 tools/make-wallpapers.py [width height]

A torii gate stands on a hill under a big moon. Each palette is one wallpaper; the same seed gives the same picture.
"""
import math
import os
import random
import sys

import cairo

W, H = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (2560, 1440)
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "desktop", "wallpapers")

# name: sky top, sky bottom, moon, ridge far, ridge near, gate/foreground, accent
PALETTES = {
    "dusk":   ("#1C0E1A", "#E0503F", "#FFE2C4", "#7A2A3A", "#3E1420", "#140C10", "#E5383B"),
    "night":  ("#070B1E", "#26386E", "#EEF2FF", "#2C3D73", "#18224A", "#0A0F24", "#E5383B"),
    "sakura": ("#2E1534", "#F4A6C6", "#FFF1F6", "#B8648F", "#6E2E5C", "#2A1027", "#E5383B"),
    "forest": ("#0B1F1A", "#7FB38A", "#F3FFE9", "#3E7461", "#1F4337", "#0B1A15", "#E5383B"),
    "ember":  ("#0B0506", "#5E1418", "#FF6B57", "#4A1216", "#2A0A0C", "#0F0507", "#F5B841"),
}


def rgb(h, a=1.0):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (a,)


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(rgb(a)[:3], rgb(b)[:3])) + (1.0,)


def ridge(rng, base, rough, n=9):
    """Midpoint displacement: a list of y values across the screen."""
    pts = [base + rng.uniform(-rough, rough), base + rng.uniform(-rough, rough)]
    amp = rough
    for _ in range(n):
        nxt = []
        for i in range(len(pts) - 1):
            nxt += [pts[i], (pts[i] + pts[i + 1]) / 2 + rng.uniform(-amp, amp)]
        nxt.append(pts[-1])
        pts, amp = nxt, amp * 0.55
    return pts


def fill_ridge(cr, ys, color):
    cr.move_to(0, H)
    for i, y in enumerate(ys):
        cr.line_to(i * W / (len(ys) - 1), y)
    cr.line_to(W, H)
    cr.close_path()
    cr.set_source_rgba(*color)
    cr.fill()


def torii(cr, x, y, s, color):
    """A torii gate seen from the front, standing on the ground at (x, y)."""
    cr.save()
    cr.translate(x, y)
    cr.scale(s, s)
    cr.set_source_rgba(*color)
    # two pillars, slightly leaning in
    for side in (-1, 1):
        cr.move_to(side * 104, 0)
        cr.line_to(side * 80, 0)
        cr.line_to(side * 86, -236)
        cr.line_to(side * 104, -236)
        cr.close_path()
        cr.fill()
        # stone base
        cr.rectangle(side * 92 - 16, -12, 32, 12)
        cr.fill()
    # nuki: the lower beam, poking out past the pillars
    cr.rectangle(-134, -186, 268, 16)
    cr.fill()
    # gakuzuka: the short post in the middle
    cr.rectangle(-9, -236, 18, 52)
    cr.fill()
    # shimaki + kasagi: the top beams, the upper one curving up at both ends
    cr.rectangle(-140, -250, 280, 16)
    cr.fill()
    cr.move_to(-176, -286)
    cr.curve_to(-120, -262, 120, -262, 176, -286)
    cr.line_to(170, -262)
    cr.curve_to(110, -246, -110, -246, -170, -262)
    cr.close_path()
    cr.fill()
    cr.restore()


def draw(name, pal):
    top, bottom, moon, far, near, fg, accent = pal
    rng = random.Random(name)
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    cr = cairo.Context(surf)

    sky = cairo.LinearGradient(0, 0, 0, H)
    sky.add_color_stop_rgba(0, *rgb(top))
    sky.add_color_stop_rgba(0.75, *rgb(bottom))
    sky.add_color_stop_rgba(1, *rgb(bottom))
    cr.set_source(sky)
    cr.paint()

    # stars, thinning toward the horizon
    for _ in range(int(W * H / 9000)):
        sx, sy = rng.uniform(0, W), rng.uniform(0, H * 0.6) ** 1.15 / (H * 0.6) ** 0.15
        r = rng.choice((0.8, 1.0, 1.2, 1.6, 2.2)) * W / 2560
        cr.arc(sx, sy, r, 0, 2 * math.pi)
        cr.set_source_rgba(1, 1, 1, rng.uniform(0.25, 0.9) * (1 - sy / (H * 0.7)))
        cr.fill()

    # moon + glow
    mx, my, mr = W * 0.68, H * 0.30, H * 0.16
    glow = cairo.RadialGradient(mx, my, mr * 0.8, mx, my, mr * 3.2)
    glow.add_color_stop_rgba(0, *rgb(moon, 0.35))
    glow.add_color_stop_rgba(1, *rgb(moon, 0.0))
    cr.set_source(glow)
    cr.paint()
    cr.arc(mx, my, mr, 0, 2 * math.pi)
    cr.set_source_rgba(*rgb(moon))
    cr.fill()

    # three ridges, far to near
    fill_ridge(cr, ridge(rng, H * 0.66, H * 0.10), mix(far, bottom, 0.35))
    fill_ridge(cr, ridge(rng, H * 0.76, H * 0.08), rgb(far))
    front = ridge(rng, H * 0.90, H * 0.05)
    # a hill for the gate, left of center
    hx = 0.30
    # flat-topped hill (a high power keeps the top level) so the gate's legs touch the ground
    front = [y - H * 0.10 * math.exp(-((i / (len(front) - 1) - hx) / 0.075) ** 4) for i, y in enumerate(front)]
    fill_ridge(cr, front, rgb(near))

    # torii gate on the hilltop
    gs = H / 1440 * 1.1
    legs = [int((W * hx + d * gs) / W * (len(front) - 1)) for d in (-104, 104)]
    torii(cr, W * hx, max(front[j] for j in legs) + H * 0.004, gs, rgb(fg))

    # foreground grass silhouette
    fill_ridge(cr, ridge(rng, H * 0.985, H * 0.02), rgb(fg))

    # 縁 (enishi) seal, bottom right
    cr.select_font_face("Noto Serif CJK JP", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(H * 0.045)
    ext = cr.text_extents("縁")
    bx, by, pad = W - H * 0.09, H - H * 0.09, H * 0.012
    cr.rectangle(bx - pad, by - ext.height - pad * 1.4, ext.x_advance + pad * 2, ext.height + pad * 2.6)
    cr.set_source_rgba(*rgb(accent, 0.85))
    cr.fill()
    cr.move_to(bx, by)
    cr.set_source_rgba(*rgb(fg))
    cr.show_text("縁")

    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"enishi-{name}.png")
    surf.write_to_png(path)
    print(path)


if __name__ == "__main__":
    for n, p in PALETTES.items():
        draw(n, p)
