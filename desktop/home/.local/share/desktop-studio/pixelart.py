"""Pixel-art sprites for the desktop pets (Coco, Mochi, Yuzu).

Every sprite is drawn with simple shapes on a tiny grid, then gets an automatic
dark outline and shading, so all views stay crisp, cute and consistent.
Sprites are cached as small cairo surfaces (a few KB each) and scaled up with
nearest-neighbour filtering when drawn.

Views: side (walk / stand / sit / lie / sleep), front (sit facing you, walk towards you),
back (walk away), top (tail-chase zoomies, curled-up sleep).
"""
import math

# palette slots
T, BASE, SHADE, LIGHT, DARK, OUT, EYE, WHITE, PINK, NOSE, BLUSH, EXTRA, EXTRA2, LEAF, INNER = range(15)


def _hex(h, a=255):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


PALETTES = {
    "coco": {BASE: "#d88f3f", SHADE: "#b06d2a", LIGHT: "#f1c27d", DARK: "#33251d", OUT: "#1a110c",
             EYE: "#140c08", WHITE: "#ffffff", PINK: "#ff7d93", NOSE: "#0d0908", BLUSH: "#ff9fb0",
             INNER: "#e8a1a0"},
    "mochi": {BASE: "#f39a45", SHADE: "#cf7429", LIGHT: "#fff1df", DARK: "#c0601e", OUT: "#3b1f0e",
              EYE: "#1d1410", WHITE: "#ffffff", PINK: "#ff8aa0", NOSE: "#ff7f95", BLUSH: "#ffa5b6",
              INNER: "#ffb3c1"},
    "yuzu": {BASE: "#a8754a", SHADE: "#87593a", LIGHT: "#c4956a", DARK: "#5e3e27", OUT: "#2c1d12",
             EYE: "#1b120c", WHITE: "#ffffff", PINK: "#ff8a9a", NOSE: "#3a281b", BLUSH: "#f0a0a0",
             EXTRA: "#ffc21a", EXTRA2: "#f29b00", LEAF: "#4caf50", INNER: "#8a5c3c"},
}


class Grid:
    """w x h cells; world coords: origin = (ox, oy) cell, y grows downwards."""

    def __init__(self, w, h, ox, oy):
        self.w, self.h, self.ox, self.oy = w, h, ox, oy
        self.c = bytearray(w * h)

    def _cells(self, x0, y0, x1, y1):
        X0 = max(0, int(math.floor(x0 + self.ox)))
        X1 = min(self.w - 1, int(math.ceil(x1 + self.ox)))
        Y0 = max(0, int(math.floor(y0 + self.oy)))
        Y1 = min(self.h - 1, int(math.ceil(y1 + self.oy)))
        for Y in range(Y0, Y1 + 1):
            for X in range(X0, X1 + 1):
                yield X, Y, X - self.ox + 0.5, Y - self.oy + 0.5

    def get(self, X, Y):
        if 0 <= X < self.w and 0 <= Y < self.h:
            return self.c[Y * self.w + X]
        return T

    def put(self, X, Y, col, mask=None):
        if 0 <= X < self.w and 0 <= Y < self.h:
            i = Y * self.w + X
            if mask is None or self.c[i] in mask:
                self.c[i] = col

    def px(self, x, y, col, mask=None):
        self.put(int(math.floor(x + self.ox)), int(math.floor(y + self.oy)), col, mask)

    def ell(self, cx, cy, rx, ry, col, mask=None):
        for X, Y, wx, wy in self._cells(cx - rx, cy - ry, cx + rx, cy + ry):
            if ((wx - cx) / rx) ** 2 + ((wy - cy) / ry) ** 2 <= 1.0:
                self.put(X, Y, col, mask)

    def rect(self, x0, y0, x1, y1, col, mask=None):
        for X, Y, wx, wy in self._cells(x0, y0, x1, y1):
            if x0 <= wx <= x1 and y0 <= wy <= y1:
                self.put(X, Y, col, mask)

    def line(self, pts, width, col, mask=None):
        r = width / 2
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            dx, dy = bx - ax, by - ay
            ll = dx * dx + dy * dy or 1e-9
            for X, Y, wx, wy in self._cells(min(ax, bx) - r, min(ay, by) - r, max(ax, bx) + r, max(ay, by) + r):
                t = max(0.0, min(1.0, ((wx - ax) * dx + (wy - ay) * dy) / ll))
                if (wx - ax - t * dx) ** 2 + (wy - ay - t * dy) ** 2 <= r * r:
                    self.put(X, Y, col, mask)

    def poly(self, pts, col, mask=None):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        for X, Y, wx, wy in self._cells(min(xs), min(ys), max(xs), max(ys)):
            inside = False
            j = len(pts) - 1
            for i in range(len(pts)):
                xi, yi = pts[i]
                xj, yj = pts[j]
                if (yi > wy) != (yj > wy) and wx < (xj - xi) * (wy - yi) / (yj - yi) + xi:
                    inside = not inside
                j = i
            if inside:
                self.put(X, Y, col, mask)

    def shade(self, base=BASE, shade=SHADE):
        """darken the bottom edge of every BASE area (cheap volume)."""
        w, c = self.w, self.c
        out = bytearray(c)
        for Y in range(self.h):
            for X in range(w):
                if c[Y * w + X] == base:
                    below = self.get(X, Y + 1)
                    if below == T:
                        out[Y * w + X] = shade
        self.c = out

    def outline(self, col=OUT):
        w, c = self.w, self.c
        out = bytearray(c)
        for Y in range(self.h):
            for X in range(w):
                if c[Y * w + X] == T:
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        if self.get(X + dx, Y + dy) not in (T,):
                            out[Y * w + X] = col
                            break
        self.c = out

    def flip(self):
        g = Grid(self.w, self.h, self.w - 1 - self.ox, self.oy)
        for Y in range(self.h):
            row = self.c[Y * self.w:(Y + 1) * self.w]
            g.c[Y * self.w:(Y + 1) * self.w] = row[::-1]
        return g


BODY = {BASE, SHADE, LIGHT, DARK}


# ============================================================================ eyes / faces
def eye(g, x, y, closed=False, small=False, lazy=False):
    if closed:
        g.px(x, y + 1, EYE)
        g.px(x + 1, y + 1, EYE)
        return
    if lazy:            # capybara "chill" eyes
        g.px(x, y, EYE)
        g.px(x + 1, y, EYE)
        g.px(x, y + 1, EYE)
        g.px(x + 1, y + 1, EYE)
        g.px(x, y - 1, DARK)
        g.px(x + 1, y - 1, DARK)
        g.px(x + 1, y, WHITE)
        return
    if small:
        g.px(x, y, EYE)
        g.px(x, y + 1, EYE)
        return
    for dx in (0, 1):
        for dy in (0, 1, 2):
            g.px(x + dx, y + dy, EYE)
    g.px(x, y, WHITE)


# ============================================================================ COCO (German Shepherd)
def dog_side(pose, f):
    """chibi side view: big round head, small body, stubby legs."""
    g = Grid(30, 28, 13, 26)
    walk = pose in ("walk", "run")
    lie = pose in ("lie", "sleep")
    sit = pose == "sit"
    wag = f % 2
    bob = -1 if walk and f % 2 else 0
    # tail (curls up behind)
    if lie:
        g.line([(-6, -2.5), (-9.5, -2.5), (-10.5, -4)], 2.8, BASE)
        g.px(-10.5, -4.6, DARK)
    elif sit:
        g.line([(-4.5, -2), (-8, -2.5), (-9, -5) if wag else (-9.5, -3.5)], 2.8, BASE)
    else:
        tip = (-9, -11 + bob) if wag else (-10, -9 + bob)
        g.line([(-5.5, -5 + bob), (-8, -7 + bob), tip], 2.8, BASE)
        g.line([(-8, -7 + bob), tip], 1.6, DARK)
    # legs
    if lie:
        g.rect(1.5, -1.8, 6.5, -0.2, LIGHT)
    elif sit:
        g.ell(-2.8, -2.4, 3.2, 2.4, BASE)                       # haunch
        g.rect(1.0, -4.5, 2.4, -0.2, SHADE)
        g.rect(2.8, -4.5, 4.2, -0.2, BASE)
        g.rect(2.6, -1.2, 4.6, -0.2, LIGHT)
    else:
        lift = [(0, 0, 0, 0), (1, 0, 0, 1), (0, 0, 0, 0), (0, 1, 1, 0)][f % 4] if walk else (0, 0, 0, 0)
        for (x, col), l in zip(((-4.6, SHADE), (1.0, SHADE), (-3.0, BASE), (2.6, BASE)), lift):
            g.rect(x, -3.6 + bob, x + 1.6, -0.2 - l, col)
            g.rect(x, -1.2 - l, x + 1.6, -0.2 - l, LIGHT if col == BASE else SHADE)
    # body
    if lie:
        g.ell(-1.5, -3.4, 6.2, 3.0, BASE)
        g.ell(-2.2, -5.2, 4.4, 1.4, DARK, BODY)
    elif sit:
        g.ell(-0.8, -5.6, 3.8, 4.2, BASE)
        g.ell(-2.2, -7.4, 2.0, 2.4, DARK, BODY)
        g.ell(1.2, -4.8, 1.6, 2.6, LIGHT, BODY)
    else:
        g.ell(-1.2, -5.2 + bob, 5.4, 3.2, BASE)
        g.ell(-2.0, -7.0 + bob, 4.0, 1.6, DARK, BODY)
        g.ell(0.0, -3.4 + bob, 3.2, 1.0, LIGHT, BODY)
    # head: big and round
    if lie:
        hx, hy = 5.2, -5.6
    elif sit:
        hx, hy = 3.0, -12.6
    else:
        hx, hy = 3.6, -10.8 + bob
    if pose == "sleep":
        hy += 0.8
    flop = 2 if pose == "sleep" else 0
    g.poly([(hx - 4.4, hy - 2.0), (hx - 3.6, hy - 8.8 + flop), (hx - 1.8, hy - 3.6)], DARK)      # back ear
    g.poly([(hx - 1.0, hy - 4.2), (hx + 0.6, hy - 9.8 + flop), (hx + 2.6, hy - 3.6)], DARK)      # front ear
    g.ell(hx, hy, 5.2, 4.8, BASE)
    g.poly([(hx - 0.1, hy - 4.6), (hx + 0.7, hy - 8.0 + flop), (hx + 1.7, hy - 4.4)], INNER)
    g.ell(hx - 3.4, hy - 1.0, 1.6, 2.4, DARK, BODY)                                         # dark back of head
    g.ell(hx + 4.6, hy + 1.2, 2.8, 2.0, DARK)                                              # black muzzle
    g.ell(hx + 1.0, hy + 2.6, 2.6, 1.4, LIGHT, BODY)                                       # cheek
    if pose in ("happy", "pant"):
        g.rect(hx + 3.6, hy + 3.0, hx + 5.0, hy + 4.8, PINK)
    g.shade()
    g.outline()
    eye(g, hx + 1.8, hy - 1.4, closed=pose == "sleep")
    g.px(hx + 7.0, hy + 0.2, NOSE)
    g.px(hx + 6.0, hy + 0.2, NOSE)
    if pose != "sleep":
        g.px(hx + 1.6, hy + 1.8, BLUSH)
        g.px(hx + 2.6, hy + 1.8, BLUSH)
    return g


def dog_front(pose, f):
    g = Grid(30, 32, 15, 30)
    wag = f % 2
    walk = pose == "walk"
    # tail peeking out (behind)
    if not walk:
        g.line([(3.5, -3), (8, -5.5) if wag else (8.5, -2), (9.5, -8) if wag else (10.5, -3)], 3.0, BASE)
        g.line([(8, -5.5) if wag else (8.5, -2), (9.5, -8) if wag else (10.5, -3)], 1.8, DARK)
    if walk:
        l1, l2 = (1, 0) if f % 2 else (0, 1)
        g.line([(-2.4, -7), (-2.4, -1 - l1)], 2.4, BASE)
        g.line([(2.4, -7), (2.4, -1 - l2)], 2.4, BASE)
        g.ell(0, -8.5, 4.4, 4.6, BASE)
    else:
        g.ell(-4.3, -2.6, 2.8, 2.6, BASE)               # haunches
        g.ell(4.3, -2.6, 2.8, 2.6, BASE)
        g.ell(0, -6.2, 4.8, 5.6, BASE)
        g.line([(-2.2, -6), (-2.2, -0.6)], 2.4, BASE)
        g.line([(2.2, -6), (2.2, -0.6)], 2.4, BASE)
    g.ell(0, -6.6, 2.6, 3.8, LIGHT, BODY)
    hy = -15.5 if not walk else -16.5
    g.poly([(-5.6, hy - 1.5), (-5.0, hy - 9.5), (-1.6, hy - 3.6)], DARK)
    g.poly([(5.6, hy - 1.5), (5.0, hy - 9.5), (1.6, hy - 3.6)], DARK)
    g.poly([(-4.6, hy - 3), (-4.4, hy - 7.4), (-2.8, hy - 3.8)], INNER)
    g.poly([(4.6, hy - 3), (4.4, hy - 7.4), (2.8, hy - 3.8)], INNER)
    g.ell(0, hy, 5.8, 5.2, BASE)
    g.ell(0, hy - 3.6, 3.4, 1.8, DARK, BODY)            # dark forehead
    g.ell(0, hy + 2.6, 3.0, 2.2, DARK)                  # black muzzle
    g.ell(-2.8, hy + 1.6, 1.6, 1.2, LIGHT, BODY)
    g.ell(2.8, hy + 1.6, 1.6, 1.2, LIGHT, BODY)
    if pose in ("happy", "beg") or f % 4 == 1:
        g.rect(-0.9, hy + 4.0, 0.9, hy + 6.2, PINK)
    g.shade()
    g.outline()
    closed = pose == "blink"
    eye(g, -3.0, hy - 1.4, closed)
    eye(g, 2.0, hy - 1.4, closed)
    g.rect(-1, hy + 1.2, 0.9, hy + 1.9, NOSE)
    g.px(-4.5, hy + 2.0, BLUSH)
    g.px(4.0, hy + 2.0, BLUSH)
    return g


def dog_back(pose, f):
    g = Grid(28, 30, 14, 28)
    l1, l2 = (1, 0) if f % 2 else (0, 1)
    g.line([(-2.6, -6), (-2.6, -1 - l1)], 2.4, BASE)
    g.line([(2.6, -6), (2.6, -1 - l2)], 2.4, BASE)
    g.ell(0, -8, 5.0, 5.0, BASE)
    g.ell(0, -9.5, 3.8, 3.4, DARK, BODY)
    hy = -15.5
    g.poly([(-5.4, hy - 1.5), (-4.8, hy - 9), (-1.6, hy - 3.6)], DARK)
    g.poly([(5.4, hy - 1.5), (4.8, hy - 9), (1.6, hy - 3.6)], DARK)
    g.ell(0, hy, 5.4, 4.8, BASE)
    g.ell(0, hy - 1.6, 3.4, 2.6, DARK, BODY)
    w = 1.5 if f % 2 else -1.5
    g.line([(0, -6), (w, -2.5), (w * 1.4, -0.5)], 3.0, BASE)
    g.line([(w, -2.5), (w * 1.4, -0.5)], 1.8, DARK)
    g.shade()
    g.outline()
    return g


def curl_top(key, angle, sleeping=False):
    """seen from above: body bent in a C, head chasing the tail. angle rotates it (tail chase)."""
    big = {"coco": 1.0, "mochi": 0.85, "yuzu": 1.1}[key]
    g = Grid(32, 32, 16, 16)
    R = (6.2 if not sleeping else 5.2) * big
    span = 3.5 if not sleeping else 4.4               # radians of body arc (open C, not a ring)
    n = 14
    pts = [(math.cos(angle + span * i / n) * R, math.sin(angle + span * i / n) * R) for i in range(n + 1)]
    # tail: from the back end, pointing away from the head
    if key != "yuzu":
        a = angle - 0.15
        t1 = (math.cos(a) * R * 1.02, math.sin(a) * R * 1.02)
        a2 = angle - (0.9 if not sleeping else 0.7)
        t2 = (math.cos(a2) * R * (1.08 if not sleeping else 0.95), math.sin(a2) * R * (1.08 if not sleeping else 0.95))
        g.line([pts[0], t1, t2], 2.8 if key == "coco" else 1.9, BASE)
        if key == "coco":
            g.px(t2[0], t2[1], DARK)
    for i, (x, y) in enumerate(pts):
        r = (2.4 + 1.0 * math.sin(math.pi * (0.25 + 0.75 * i / n))) * big
        g.ell(x, y, r, r, BASE)
    if key == "coco":
        for x, y in pts[3:-4]:
            g.ell(x, y, 1.1, 1.1, DARK, BODY)
    elif key == "mochi":
        for i, (x, y) in enumerate(pts[1:-2]):
            if i % 3 == 1:
                ang = math.atan2(y, x)
                g.line([(x - math.cos(ang) * 1.8, y - math.sin(ang) * 1.8), (x + math.cos(ang) * 1.8, y + math.sin(ang) * 1.8)], 1.0, DARK, BODY)
    else:
        for x, y in pts[2:-2]:
            g.ell(x, y, 1.4, 1.4, LIGHT, BODY)
    # head, a bit past the end of the arc, facing along the circle
    ah = angle + span + 0.55
    hx, hy = math.cos(ah) * R, math.sin(ah) * R
    if sleeping:
        hx, hy = hx * 0.75, hy * 0.75
    hr = (4.6 if key == "coco" else 4.1) * big
    tx, ty = -math.sin(ah), math.cos(ah)          # direction the head faces
    nx, ny = math.cos(ah), math.sin(ah)           # outward
    for s in (-1, 1):                             # ears, pointing backwards
        bx, by = hx + nx * s * 2.4 - tx * 1.4, hy + ny * s * 2.4 - ty * 1.4
        tipx, tipy = bx + nx * s * 1.6 - tx * 3.2, by + ny * s * 1.6 - ty * 3.2
        if key == "coco":
            g.poly([(bx + tx * 1.4, by + ty * 1.4), (tipx, tipy), (bx - nx * s * 1.8, by - ny * s * 1.8)], DARK)
        elif key == "mochi":
            g.poly([(bx + tx * 1.0, by + ty * 1.0), (bx + nx * s * 1.4 - tx * 2.2, by + ny * s * 1.4 - ty * 2.2), (bx - nx * s * 1.4, by - ny * s * 1.4)], BASE)
        else:
            g.ell(bx - tx * 0.6, by - ty * 0.6, 1.2, 1.2, DARK)
    g.ell(hx, hy, hr, hr, BASE)
    snx, sny = hx + tx * hr * 0.9, hy + ty * hr * 0.9
    if key == "coco":
        g.ell(snx + tx * 0.6, sny + ty * 0.6, 1.7, 1.7, DARK)
    elif key == "yuzu":
        g.ell(snx, sny, 2.8, 2.8, BASE)
        g.ell(snx + tx * 0.6, sny + ty * 0.6, 2.0, 2.0, INNER, BODY)
        g.ell(hx - tx * 1.0, hy - ty * 1.0, 1.9, 1.9, EXTRA)
    else:
        g.ell(snx - tx * 0.4, sny - ty * 0.4, 1.4, 1.4, LIGHT, BODY)
    g.shade()
    g.outline()
    for s in (-1, 1):
        ex, ey = hx + nx * s * 1.7 + tx * 0.9, hy + ny * s * 1.7 + ty * 0.9
        g.px(ex, ey, EYE)
        if not sleeping:
            g.px(ex - tx * 0.9, ey - ty * 0.9, EYE)
    g.px(snx + tx * 1.5, sny + ty * 1.5, NOSE)
    return g


# ============================================================================ MOCHI (cat)
def cat_side(pose, f):
    """chibi side view cat."""
    g = Grid(28, 26, 12, 24)
    walk = pose in ("walk", "run")
    lie = pose in ("lie", "sleep")
    sit = pose == "sit"
    bow = pose == "bow"
    wag = f % 2
    bob = -1 if walk and f % 2 else 0
    # tail: long, curls up into a hook
    if lie:
        g.line([(-5, -2), (-8.5, -2), (-9.5, -4.2)], 1.8, BASE)
    elif sit:
        g.line([(-3.5, -1.2), (-7, -1.2), (-8, -3.4)], 1.8, BASE)
    else:
        hook = (-6.6, -16 + bob) if wag else (-8.8, -15 + bob)
        g.line([(-4.5, -4.5 + bob), (-7, -7 + bob), (-8, -11 + bob), (-7.8, -14 + bob), hook], 1.8, BASE)
        g.px(hook[0], hook[1], DARK)
    # legs
    if lie:
        g.rect(1.5, -1.6, 6, -0.2, LIGHT)
    elif sit:
        g.ell(-2.2, -2.2, 2.8, 2.2, BASE)
        g.rect(1.2, -4, 2.4, -0.2, SHADE)
        g.rect(2.6, -4, 3.8, -0.2, LIGHT)
    elif bow:
        g.rect(1.5, -1.6, 7.5, -0.2, LIGHT)
        g.rect(-4.5, -4.5, -3.3, -0.2, SHADE)
        g.rect(-3.0, -4.5, -1.8, -0.2, BASE)
    else:
        lift = [(0, 0, 0, 0), (1, 0, 0, 1), (0, 0, 0, 0), (0, 1, 1, 0)][f % 4] if walk else (0, 0, 0, 0)
        for (x, col), l in zip(((-4.0, SHADE), (1.0, SHADE), (-2.6, BASE), (2.4, BASE)), lift):
            g.rect(x, -3.2 + bob, x + 1.3, -0.2 - l, col)
            g.px(x + 0.6, -0.6 - l, LIGHT)
    # body
    if lie:
        g.ell(-1.2, -3.0, 5.6, 2.7, BASE)
    elif sit:
        g.ell(-0.4, -5.0, 3.2, 3.8, BASE)
        g.ell(1.0, -4.4, 1.4, 2.6, LIGHT, BODY)
    elif bow:
        g.poly([(-5.5, -8), (3.5, -3.6), (3.5, -1.6), (-5.5, -3.6)], BASE)
        g.ell(-4.5, -5.6, 2.4, 2.6, BASE)
    else:
        g.ell(-0.8, -4.8 + bob, 4.8, 2.7, BASE)
        g.ell(0.4, -3.2 + bob, 2.8, 0.9, LIGHT, BODY)
    if not (sit or lie or bow):
        for sx in (-3.2, -1.2):
            g.line([(sx, -7.6 + bob), (sx - 0.3, -5.6 + bob)], 1.0, DARK, BODY)
    # head
    if lie:
        hx, hy = 4.6, -4.8
    elif sit:
        hx, hy = 2.8, -11.0
    elif bow:
        hx, hy = 5.0, -4.6
    else:
        hx, hy = 3.4, -9.4 + bob
    g.poly([(hx - 4.2, hy - 1.6), (hx - 3.6, hy - 7.2), (hx - 0.8, hy - 3.8)], BASE)      # back ear
    g.poly([(hx - 0.4, hy - 3.9), (hx + 1.8, hy - 7.6), (hx + 3.4, hy - 2.6)], BASE)      # front ear
    g.poly([(hx + 0.4, hy - 3.6), (hx + 1.6, hy - 6.0), (hx + 2.4, hy - 3.2)], INNER)
    g.ell(hx, hy, 4.9, 4.3, BASE)
    g.line([(hx - 1.6, hy - 4.2), (hx - 1.4, hy - 2.6)], 1.0, DARK, BODY)
    g.line([(hx - 3.2, hy - 3.4), (hx - 2.8, hy - 2.2)], 1.0, DARK, BODY)
    g.ell(hx + 2.2, hy + 2.0, 2.4, 1.6, LIGHT, BODY)                                     # muzzle
    g.shade()
    g.outline()
    eye(g, hx + 1.4, hy - 1.4, closed=pose == "sleep")
    g.px(hx + 4.6, hy + 0.6, NOSE)
    if pose != "sleep":
        g.px(hx + 1.0, hy + 1.8, BLUSH)
        g.px(hx + 2.0, hy + 1.8, BLUSH)
    return g


def cat_front(pose, f):
    g = Grid(28, 28, 14, 26)
    walk = pose == "walk"
    wag = f % 2
    if not walk:
        g.line([(3.5, -1.5), (7, -1.5), (8.5, -4) if wag else (8, -5.5), (7.5, -7) if wag else (9.2, -7.5)], 2.0, BASE)
    if walk:
        l1, l2 = (1, 0) if f % 2 else (0, 1)
        g.line([(-2, -5), (-2, -1 - l1)], 2.0, LIGHT)
        g.line([(2, -5), (2, -1 - l2)], 2.0, LIGHT)
        g.ell(0, -6.5, 3.8, 3.8, BASE)
    else:
        g.ell(-3.6, -2.2, 2.4, 2.2, BASE)
        g.ell(3.6, -2.2, 2.4, 2.2, BASE)
        g.ell(0, -5.2, 4.0, 4.6, BASE)
        g.line([(-1.6, -5), (-1.6, -0.6)], 2.0, LIGHT)
        g.line([(1.6, -5), (1.6, -0.6)], 2.0, LIGHT)
    g.ell(0, -5.6, 2.2, 3.2, LIGHT, BODY)
    hy = -12.5 if not walk else -12.8
    g.poly([(-5.6, hy - 0.5), (-5.0, hy - 7.2), (-1.2, hy - 3.6)], BASE)
    g.poly([(5.6, hy - 0.5), (5.0, hy - 7.2), (1.2, hy - 3.6)], BASE)
    g.poly([(-4.6, hy - 2.2), (-4.4, hy - 5.4), (-2.6, hy - 3.6)], INNER)
    g.poly([(4.6, hy - 2.2), (4.4, hy - 5.4), (2.6, hy - 3.6)], INNER)
    g.ell(0, hy, 5.6, 4.6, BASE)
    g.line([(-1.2, hy - 4.2), (-1.2, hy - 2.6)], 1.0, DARK, BODY)
    g.line([(1.2, hy - 4.2), (1.2, hy - 2.6)], 1.0, DARK, BODY)
    g.ell(0, hy + 2.2, 2.6, 1.6, LIGHT, BODY)
    g.shade()
    g.outline()
    closed = pose == "blink"
    eye(g, -3.0, hy - 1.2, closed)
    eye(g, 2.0, hy - 1.2, closed)
    g.px(-0.5, hy + 1.0, NOSE)
    g.px(0.5, hy + 1.0, NOSE)
    g.px(-4.2, hy + 1.8, BLUSH)
    g.px(3.8, hy + 1.8, BLUSH)
    return g


def cat_back(pose, f):
    g = Grid(26, 28, 13, 26)
    l1, l2 = (1, 0) if f % 2 else (0, 1)
    g.line([(-2.2, -5), (-2.2, -1 - l1)], 2.0, BASE)
    g.line([(2.2, -5), (2.2, -1 - l2)], 2.0, BASE)
    g.ell(0, -6.5, 4.0, 4.0, BASE)
    for sx in (-1.6, 0, 1.6):
        g.line([(sx, -9.5), (sx, -7.5)], 1.0, DARK, BODY)
    hy = -12.5
    g.poly([(-5.2, hy - 0.5), (-4.6, hy - 7), (-1.2, hy - 3.6)], BASE)
    g.poly([(5.2, hy - 0.5), (4.6, hy - 7), (1.2, hy - 3.6)], BASE)
    g.ell(0, hy, 5.2, 4.4, BASE)
    w = 2 if f % 2 else -2
    g.line([(0, -4), (w * 0.8, -8), (w, -12)], 2.0, BASE)
    g.shade()
    g.outline()
    return g


# ============================================================================ YUZU (capybara)
def yuzu_fruit(g, x, y):
    g.ell(x, y, 2.2, 2.0, EXTRA)
    g.px(x + 0.8, y + 0.8, EXTRA2)
    g.px(x - 0.8, y - 1.0, WHITE)
    g.px(x + 1.4, y - 2.6, LEAF)
    g.px(x + 2.4, y - 2.6, LEAF)


def capy_side(pose, f):
    """chibi side view capybara: round loaf body, big square-ish head."""
    g = Grid(32, 26, 14, 24)
    walk = pose in ("walk", "run")
    lie = pose in ("lie", "sleep", "bath")
    sit = pose == "sit"
    bob = -1 if walk and f % 2 else 0
    if lie:
        g.ell(-1.5, -3.6, 7.6, 3.6, BASE)
        g.rect(3, -1.4, 5.6, -0.2, SHADE)
    elif sit:
        g.ell(-3.0, -2.8, 3.8, 2.8, BASE)
        g.rect(1.2, -3.4, 2.8, -0.2, SHADE)
        g.rect(3.0, -3.4, 4.6, -0.2, BASE)
        g.ell(-1.2, -5.8, 5.4, 4.4, BASE)
    else:
        lift = [(0, 0, 0, 0), (1, 0, 0, 1), (0, 0, 0, 0), (0, 1, 1, 0)][f % 4] if walk else (0, 0, 0, 0)
        for (x, col), l in zip(((-6.0, SHADE), (1.6, SHADE), (-4.2, BASE), (3.4, BASE)), lift):
            g.rect(x, -3.0 + bob, x + 1.9, -0.2 - l, col)
        g.ell(-1.2, -5.6 + bob, 7.4, 4.0, BASE)
    g.ell(-1.6, -7.8 + bob if not lie else -5.6, 5.6, 1.3, LIGHT, BODY)
    if lie:
        hx, hy = 6.2, -5.4
    elif sit:
        hx, hy = 4.4, -10.4
    else:
        hx, hy = 5.6, -8.4 + bob
    if pose == "sleep":
        hy += 0.6
    g.ell(hx - 2.6, hy - 3.8, 1.3, 1.2, DARK)                                 # tiny ear
    g.ell(hx - 0.4, hy - 0.2, 4.4, 3.8, BASE)                                # big head
    g.rect(hx + 1.0, hy - 2.6, hx + 5.2, hy + 3.0, BASE)                     # long square snout
    g.ell(hx + 4.6, hy + 0.6, 1.6, 2.6, BASE)
    g.ell(hx + 3.6, hy + 1.2, 2.4, 1.9, INNER, BODY)
    g.shade()
    g.outline()
    eye(g, hx - 0.6, hy - 1.6, closed=pose == "sleep", lazy=pose != "sleep")
    g.px(hx + 5.4, hy - 1.2, NOSE)
    g.px(hx + 3.4, hy + 2.4, NOSE)
    g.px(hx + 4.4, hy + 2.4, NOSE)
    if pose != "sleep":
        g.px(hx + 0.6, hy + 1.2, BLUSH)
    yuzu_fruit(g, hx - 1.0, hy - 5.6)
    return g


def capy_front(pose, f):
    g = Grid(30, 28, 15, 26)
    walk = pose == "walk"
    if walk:
        l1, l2 = (1, 0) if f % 2 else (0, 1)
        g.line([(-3, -4), (-3, -1 - l1)], 2.6, BASE)
        g.line([(3, -4), (3, -1 - l2)], 2.6, BASE)
        g.ell(0, -6.5, 6.0, 4.6, BASE)
    else:
        g.ell(0, -5.2, 7.0, 5.2, BASE)
        g.line([(-2.6, -4), (-2.6, -0.6)], 2.6, BASE)
        g.line([(2.6, -4), (2.6, -0.6)], 2.6, BASE)
    g.ell(0, -5.4, 3.6, 3.4, LIGHT, BODY)
    hy = -12.8
    g.ell(-4.4, hy - 3.6, 1.4, 1.2, DARK)
    g.ell(4.4, hy - 3.6, 1.4, 1.2, DARK)
    g.ell(0, hy, 5.4, 4.6, BASE)
    g.rect(-4.6, hy - 1, 4.6, hy + 2, BASE)
    g.ell(0, hy + 2.0, 3.6, 2.6, INNER)
    g.shade()
    g.outline()
    closed = pose == "blink"
    eye(g, -3.6, hy - 1.6, closed, lazy=not closed)
    eye(g, 2.6, hy - 1.6, closed, lazy=not closed)
    g.px(-1.2, hy + 1.0, NOSE)
    g.px(1.0, hy + 1.0, NOSE)
    if pose == "yawn":
        g.rect(-1.0, hy + 3.0, 1.0, hy + 4.8, PINK)
    g.px(-4.6, hy + 1.8, BLUSH)
    g.px(4.4, hy + 1.8, BLUSH)
    yuzu_fruit(g, 0, hy - 6.4)
    return g


def capy_back(pose, f):
    g = Grid(28, 28, 14, 26)
    l1, l2 = (1, 0) if f % 2 else (0, 1)
    g.line([(-3, -4), (-3, -1 - l1)], 2.6, BASE)
    g.line([(3, -4), (3, -1 - l2)], 2.6, BASE)
    g.ell(0, -6.5, 6.4, 5.0, BASE)
    hy = -12.6
    g.ell(-4, hy - 3.4, 1.4, 1.2, DARK)
    g.ell(4, hy - 3.4, 1.4, 1.2, DARK)
    g.ell(0, hy, 5.0, 4.2, BASE)
    g.shade()
    g.outline()
    yuzu_fruit(g, 0, hy - 5.8)
    return g


BUILDERS = {
    "coco": (dog_side, dog_front, dog_back),
    "mochi": (cat_side, cat_front, cat_back),
    "yuzu": (capy_side, capy_front, capy_back),
}


# ============================================================================ cache -> cairo surfaces
_cache = {}


def sprite(key, view, pose="stand", frame=0, facing=1, angle=0.0):
    """Return (cairo.ImageSurface, ox, oy) where (ox, oy) is the anchor cell (feet / centre)."""
    import cairo
    if view == "top":
        step = round(angle / (2 * math.pi) * 16) % 16
        ck = (key, "top", pose == "sleep", step)
    else:
        ck = (key, view, pose, frame, facing)
    hit = _cache.get(ck)
    if hit:
        return hit
    side, front, back = BUILDERS[key]
    if view == "top":
        g = curl_top(key, step * 2 * math.pi / 16, sleeping=pose == "sleep")
    elif view == "front":
        g = front(pose, frame)
    elif view == "back":
        g = back(pose, frame)
    else:
        g = side(pose, frame)
        if facing < 0:
            g = g.flip()
    pal = PALETTES[key]
    cols = {i: _hex(v) for i, v in pal.items()}
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, g.w, g.h)
    stride = surf.get_stride()
    data = surf.get_data()
    for Y in range(g.h):
        for X in range(g.w):
            v = g.c[Y * g.w + X]
            if v:
                r, gg, b, a = cols.get(v, (255, 0, 255, 255))
                i = Y * stride + X * 4
                data[i:i + 4] = bytes((b, gg, r, a))      # premultiplied BGRA (opaque)
    surf.mark_dirty()
    res = (surf, g.ox, g.oy)
    if len(_cache) > 400:
        _cache.clear()
    _cache[ck] = res
    return res


def draw(cr, key, view, pose, frame, facing, x, y, px, angle=0.0, alpha=1.0, dscale=1.0):
    """Draw a sprite with its anchor at (x, y); px = logical px per art pixel.
    dscale = display scale: the top-left corner is snapped to whole device pixels so art stays crisp."""
    import cairo
    surf, ox, oy = sprite(key, view, pose, frame, facing, angle)
    cr.save()
    cr.translate(round((x - ox * px) * dscale) / dscale, round((y - oy * px) * dscale) / dscale)
    cr.scale(px, px)
    cr.set_source_surface(surf, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_NEAREST)
    if alpha < 1:
        cr.paint_with_alpha(alpha)
    else:
        cr.paint()
    cr.restore()
    return surf.get_width() * px, surf.get_height() * px, ox * px, oy * px


def sheet(path, px=4):
    import cairo
    rows = []
    for key in ("coco", "mochi", "yuzu"):
        row = [("side", "stand", 0, 1), ("side", "walk", 1, 1), ("side", "walk", 3, -1), ("side", "sit", 0, 1),
               ("side", "lie", 0, 1), ("side", "sleep", 0, 1), ("side", "happy", 1, 1),
               ("front", "sit", 0, 1), ("front", "happy", 1, 1), ("front", "walk", 0, 1),
               ("back", "walk", 0, 1), ("top", "stand", 0, 1), ("top", "sleep", 0, 1)]
        if key == "mochi":
            row[6] = ("side", "bow", 0, 1)
        rows.append((key, row))
    W, H = 13 * 40 * px // 1, 3 * 36 * px
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    cr = cairo.Context(surf)
    cr.set_source_rgb(0.22, 0.24, 0.3)
    cr.paint()
    for r, (key, row) in enumerate(rows):
        for c, (view, pose, fr, face) in enumerate(row):
            ang = 0.7 if view == "top" else 0
            y = r * 36 * px + 32 * px if view != "top" else r * 36 * px + 17 * px
            draw(cr, key, view, pose, fr, face, c * 40 * px + 20 * px, y, px, ang)
    surf.write_to_png(path)


if __name__ == "__main__":
    import sys
    sheet(sys.argv[1] if len(sys.argv) > 1 else "/tmp/sheet.png")
