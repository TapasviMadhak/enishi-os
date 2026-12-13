#!/usr/bin/env python3
"""Draw the Kitsune OS wallpapers (original art, CC BY 4.0) into desktop/wallpapers/.

    python3 tools/make-wallpapers.py [width height]

A fox sits on a ridge under a big moon. Each palette is one wallpaper; the same seed gives the same picture.
"""
import math
import os
import random
import sys

import cairo

W, H = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (2560, 1440)
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "desktop", "wallpapers")

# name: sky top, sky bottom, moon, ridge far, ridge near, fox/foreground, accent
PALETTES = {
    "dusk":   ("#24163A", "#FF8A4C", "#FFE6B8", "#8A3F6B", "#4A2148", "#1A0E1F", "#FFB347"),
    "night":  ("#070B1E", "#26386E", "#EEF2FF", "#2C3D73", "#18224A", "#0A0F24", "#9FB6FF"),
    "sakura": ("#2E1534", "#F4A6C6", "#FFF1F6", "#B8648F", "#6E2E5C", "#2A1027", "#FFD1E3"),
    "forest": ("#0B1F1A", "#7FB38A", "#F3FFE9", "#3E7461", "#1F4337", "#0B1A15", "#C9F2B5"),
    "ember":  ("#0E0606", "#7A1E1E", "#FFD9C2", "#5A1717", "#330C0C", "#120404", "#FF6A3D"),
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


def fox(cr, x, y, s, color):
    """Sitting fox in profile, facing right and looking up at the moon. (x, y) = where it sits."""
    cr.save()
    cr.translate(x, y)
    cr.scale(s, s)
    cr.set_source_rgba(*color)
    # bushy tail lying on the ground, curling up at the tip
    cr.move_to(-30, -2)
    cr.curve_to(-90, 4, -150, -2, -178, -34)
    cr.curve_to(-190, -48, -186, -66, -170, -72)     # tip
    cr.curve_to(-168, -52, -150, -40, -118, -44)
    cr.curve_to(-90, -48, -60, -46, -38, -40)
    cr.close_path()
    cr.fill()
    # body: rounded back on the left, upright chest on the right
    cr.move_to(-52, 0)
    cr.curve_to(-70, -60, -40, -118, 2, -138)
    cr.line_to(40, -132)
    cr.curve_to(52, -100, 48, -60, 44, -20)
    cr.line_to(46, 0)
    cr.close_path()
    cr.fill()
    # front legs
    cr.rectangle(30, -70, 14, 70)
    cr.fill()
    # neck + head tilted up, long pointed snout
    cr.move_to(0, -132)
    cr.curve_to(-4, -168, 14, -196, 44, -204)
    cr.curve_to(62, -210, 80, -222, 112, -240)      # top of snout
    cr.line_to(106, -228)                           # nose
    cr.curve_to(84, -206, 66, -186, 50, -170)       # jaw
    cr.curve_to(46, -152, 44, -140, 40, -130)
    cr.close_path()
    cr.fill()
    # tall ears
    for base_l, tip, base_r in (((8, -192), (2, -262), (34, -204)), ((26, -200), (36, -264), (52, -206))):
        cr.move_to(*base_l)
        cr.line_to(*tip)
        cr.line_to(*base_r)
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
    # a hill for the fox, left of center
    hx = 0.30
    front = [y - H * 0.10 * math.exp(-((i / (len(front) - 1) - hx) ** 2) / 0.006) for i, y in enumerate(front)]
    fill_ridge(cr, front, rgb(near))

    # fox on the hilltop
    i = int(hx * (len(front) - 1))
    fox(cr, W * hx, front[i] + H * 0.004, H / 1440 * 1.05, rgb(fg))

    # foreground grass silhouette
    fill_ridge(cr, ridge(rng, H * 0.985, H * 0.02), rgb(fg))

    # 狐 (kitsune) seal, bottom right
    cr.select_font_face("Noto Serif CJK JP", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(H * 0.045)
    ext = cr.text_extents("狐")
    bx, by, pad = W - H * 0.09, H - H * 0.09, H * 0.012
    cr.rectangle(bx - pad, by - ext.height - pad * 1.4, ext.x_advance + pad * 2, ext.height + pad * 2.6)
    cr.set_source_rgba(*rgb(accent, 0.85))
    cr.fill()
    cr.move_to(bx, by)
    cr.set_source_rgba(*rgb(fg))
    cr.show_text("狐")

    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"kitsune-{name}.png")
    surf.write_to_png(path)
    print(path)


if __name__ == "__main__":
    for n, p in PALETTES.items():
        draw(n, p)
