#!/usr/bin/env python3
"""Desktop pets: Coco (German Shepherd), Mochi (cat) and Yuzu (capybara), in pixel art.

One small process. Each pet is its own tiny transparent layer-shell window that moves around
the screen (much cheaper than a full-screen overlay); clicks only land on the pets themselves.

  pets.py              run (normally started through ~/.local/bin/pets)
  pets.py --sheet F    render all sprites to a PNG (art testing, no Wayland needed)

Settings: ~/.config/desktop-studio/pets.json (Appearance -> Pets), watched live; the process
exits on its own when no pet is on. Hidden while Gaming mode is on or a game is fullscreen.

Movement: "follow" (follow the cursor, sit near it facing you), "roam" (whole screen), "bottom".
Interact: click = pet, double-click = trick, drag = carry, scroll = brush, right-click = menu.
"""
import json
import math
import os
import random
import sys
import time

HOME = os.path.expanduser("~")
CONF = os.path.join(HOME, ".config/desktop-studio/pets.json")
STATE_DIR = os.path.join(HOME, ".local/state/desktop-studio")
STATE = os.path.join(STATE_DIR, "pets-state.json")
CACHE = os.path.join(HOME, ".cache/desktop-studio")
GAMING_FLAG = os.path.join(CACHE, "gaming")
RUN = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
PIDF = os.path.join(RUN, "desktop-pets.pid")
IGNORE_GAMING = os.environ.get("PETS_IGNORE_GAMING") == "1"   # test hook only

ORDER = ("yuzu", "coco", "mochi")      # window stacking: later = on top (Mochi can sit on Yuzu)
DEFAULT_CONF = {
    "enabled": True, "size": 0.7, "move": "follow",
    "pets": {"coco": {"on": True, "name": "Coco"}, "mochi": {"on": False, "name": "Mochi"},
             "yuzu": {"on": False, "name": "Yuzu"}},
}
INFO = {
    "coco": dict(kind="dog", speed=95, run=260, says=["Woof!", "Arf!", "Boof", "*wag wag*", "Woof woof!"],
                 food="🍖", treat="🦴", toy="⚽", slot=(-62, 46)),
    "mochi": dict(kind="cat", speed=80, run=230, says=["Meow~", "Mrrp?", "Nya!", "Purr…", "Mew"],
                  food="🐟", treat="🐟", toy="🧶", slot=(64, 42)),
    "yuzu": dict(kind="capy", speed=45, run=110, says=["…", "Hm.", "*chill*", "Okay.", "*munch*"],
                 food="🍉", treat="🍉", toy="⚽", slot=(4, 92)),
}


def load_conf():
    c = json.loads(json.dumps(DEFAULT_CONF))
    try:
        user = json.load(open(CONF))
        for k in ("enabled", "size", "move"):
            if k in user:
                c[k] = user[k]
        for k, v in user.get("pets", {}).items():
            if k in c["pets"]:
                c["pets"][k].update(v)
    except (OSError, ValueError):
        pass
    return c


def save_conf(c):
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    tmp = CONF + ".tmp"
    json.dump(c, open(tmp, "w"), indent=2)
    os.replace(tmp, CONF)


def pixel_size(size, dscale=1.0):
    """logical px per art pixel, chosen so one art pixel = a whole number of screen pixels (crisp)."""
    dev = 2 if size < 0.8 else (3 if size < 1.1 else 4)     # Small / Medium / Large
    return dev / max(dscale, 1.0)


def position_step(dscale):
    """smallest logical step that is a whole number of device pixels (1.25 -> 4, 1.5 -> 2, 1 -> 1)."""
    for n in range(1, 9):
        if abs(n * dscale - round(n * dscale)) < 1e-6:
            return n
    return 1


# =============================================================================== small drawings
def heart(cr, x, y, s, a=1.0):
    rows = (".X.X.", "XXXXX", ".XXX.", "..X..")
    cr.set_source_rgba(1, 0.38, 0.52, a)
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch == "X":
                cr.rectangle(round(x + (i - 2.5) * s), round(y + (j - 2) * s), s, s)
    cr.fill()


def sparkle(cr, x, y, s, a=1.0):
    cr.set_source_rgba(1, 0.95, 0.55, a)
    for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
        cr.rectangle(round(x + dx * s), round(y + dy * s), s, s)
    cr.fill()


def draw_ball(cr, kind, x, y, s):
    rows = (".XXX.", "XXXXX", "XXXXX", "XXXXX", ".XXX.")
    col = (0.93, 0.42, 0.6) if kind == "🧶" else (0.85, 0.95, 0.25)
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch == "X":
                edge = i in (0, 4) or j in (0, 4) or (i, j) in ((1, 0), (3, 0), (1, 4), (3, 4))
                cr.set_source_rgb(*[c * (0.72 if edge else 1) for c in col])
                cr.rectangle(round(x + (i - 2.5) * s), round(y + (j - 2.5) * s), s, s)
                cr.fill()
    cr.set_source_rgba(1, 1, 1, 0.9)
    cr.rectangle(round(x - 1.5 * s), round(y - 1.5 * s), s, s)
    cr.fill()


def draw_bowl(cr, x, y, s, food):
    cr.set_source_rgb(0.2, 0.08, 0.08)
    cr.rectangle(round(x - 5 * s), round(y - 4 * s), 10 * s, 4 * s)
    cr.fill()
    cr.set_source_rgb(0.88, 0.28, 0.3)
    cr.rectangle(round(x - 4 * s), round(y - 3 * s), 8 * s, 2 * s)
    cr.fill()
    if food > 0:
        cr.set_source_rgb(0.6, 0.36, 0.2)
        w = max(1, round(6 * food))
        cr.rectangle(round(x - w / 2 * s), round(y - 5 * s), w * s, s)
        cr.fill()


def draw_spring(cr, x, y, s, t, front=False):
    w, h = 13, 4
    for j in range(h):
        half = round(w * math.sqrt(max(0.0, 1 - ((j + 0.5 - h / 2) / (h / 2)) ** 2)))
        if front and j < h // 2:
            continue
        cr.set_source_rgb(0.42, 0.38, 0.36)
        cr.rectangle(round(x - (half + 1) * s), round(y + (j - h) * s), (2 * half + 2) * s, s)
        cr.fill()
        cr.set_source_rgba(0.45, 0.78, 0.95, 0.95)
        cr.rectangle(round(x - (half - 1) * s), round(y + (j - h) * s), max(0, 2 * half - 2) * s, s)
        cr.fill()
    if not front:
        cr.set_source_rgba(1, 1, 1, 0.5)
        for i in range(3):
            xx = x + (i - 1) * 6 * s + round(math.sin(t * 2 + i)) * s
            cr.rectangle(round(xx), round(y - 3 * s), 2 * s, s)
        cr.fill()


# =============================================================================== simulation
class Pet:
    def __init__(self, key, name, x, y):
        self.key, self.name, self.info = key, name, INFO[key]
        self.kind = self.info["kind"]
        self.x, self.y, self.z, self.vz = x, y, 0.0, 0.0
        self.face, self.view = random.choice((-1, 1)), "side"
        self.state, self.timer = "idle", random.uniform(0.5, 2)
        self.tx, self.ty = x, y
        self.anim, self.spin, self.t = 0.0, 0.0, random.uniform(0, 9)
        self.blink_at, self.blinking = time.monotonic() + 2, 0.0
        self.bubble, self.bubble_until = "", 0.0
        self.hover = False
        self.ride_on = None
        self.prop, self.prop_x, self.prop_y, self.food = None, 0.0, 0.0, 0.0
        self.parts = []
        self.stats = {"hunger": 30.0, "happy": 70.0, "energy": 80.0, "pets": 0, "fed": 0, "played": 0}
        self.greet_with = None
        self.moving = False

    def say(self, text, secs=2.2):
        self.bubble, self.bubble_until = text, time.monotonic() + secs

    def particle(self, kind, dx, dy, vx, vy, life):
        if len(self.parts) < 24:
            self.parts.append([kind, self.x + dx, self.y + dy, vx, vy, life, life])


class Ball:
    def __init__(self, kind, x, y, vx, vy):
        self.kind, self.x, self.y, self.vx, self.vy = kind, x, y, vx, vy
        self.z, self.vz = 10.0, 120.0
        self.held_by, self.rest = None, 0.0


class World:
    def __init__(self):
        self.SW, self.SH = 1536, 864
        self.top = 40                  # bar height
        self.px = 3
        self.dscale = 1.0
        self.move = "follow"
        self.pets = {}
        self.ball = None
        self.menu = None               # (pet key, None, until)
        self.cursor = (self.SW / 2, self.SH / 2)
        self.cursor_moved = 0.0
        self.night = False

    # ---------------------------------------------------------------- geometry
    def clamp(self, p):
        m = 8 * self.px
        p.x = min(max(p.x, m), self.SW - m)
        p.y = min(max(p.y, 22 * self.px), self.SH - 4)
        if self.move == "bottom" and p.state != "held":
            p.y = self.SH - 4

    def rand_point(self, near=None, radius=260):
        m = 30
        if self.move == "bottom":
            return random.uniform(m, self.SW - m), self.SH - 4
        if near:
            x = near[0] + random.uniform(-radius, radius)
            y = near[1] + random.uniform(-radius * 0.6, radius * 0.6)
        else:
            x, y = random.uniform(m, self.SW - m), random.uniform(self.top + 120, self.SH - 10)
        return min(max(x, m), self.SW - m), min(max(y, self.top + 90), self.SH - 6)

    def slot(self, p):
        """where this pet sits around the cursor (below it, so it never covers what you point at)."""
        ox, oy = p.info["slot"]
        sc = self.px / 3
        x, y = self.cursor[0] + ox * sc, self.cursor[1] + oy * sc
        if y > self.SH - 6:            # cursor near the bottom: sit beside it instead
            y = self.cursor[1] + 10
            x = self.cursor[0] + math.copysign(80 + abs(ox) * sc, ox or 1)
        return min(max(x, 30), self.SW - 30), min(max(y, 30 * self.px), self.SH - 4)

    # ---------------------------------------------------------------- AI
    def choose(self, p):
        st = p.stats
        others = [o for o in self.pets.values() if o is not p]
        opts = [("walk", 26), ("sitfront", 24), ("sit", 10), ("idle", 10), ("lie", 8)]
        if st["energy"] < 25 or (self.night and random.random() < 0.4):
            opts.append(("sleep", 60))
        if st["hunger"] > 70:
            opts.append(("beg", 30))
        if p.kind == "dog" and st["energy"] > 50:
            opts += [("zoomies", 8), ("bark", 5)]
        if p.kind == "cat":
            opts += [("bow", 7), ("zoomies", 3)]
            capy = self.pets.get("yuzu")
            if capy and capy.state in ("idle", "sit", "lie", "sitfront", "sleep"):
                opts.append(("ride", 8))
        if p.kind == "capy":
            opts += [("bath", 6), ("sitfront", 10), ("yawn", 5)]
        if others:
            opts.append(("greet", 7))
        r = random.uniform(0, sum(w for _, w in opts))
        for name, w in opts:
            r -= w
            if r <= 0:
                return name
        return "idle"

    def start(self, p, state, timer=None):
        p.state = state
        if state not in ("eat", "bath"):
            p.prop = None
        if p.ride_on and state != "ride":
            p.ride_on = None
        T = {"idle": (1.5, 4), "sit": (4, 9), "sitfront": (5, 12), "lie": (6, 14), "sleep": (30, 70),
             "bow": (1.8, 2.4), "zoomies": (2.6, 3.6), "bark": (1.2, 1.6), "beg": (4, 6), "bath": (15, 30),
             "eat": (4.5, 4.5), "happy": (1.4, 1.8), "yawn": (2, 2.5), "walk": (25, 25), "follow": (30, 30),
             "greet": (20, 20), "ride": (25, 40), "chase": (20, 20), "fetch": (20, 20), "come": (20, 20)}
        lo, hi = T.get(state, (2, 3))
        p.timer = timer if timer is not None else random.uniform(lo, hi)
        if state == "walk":
            p.tx, p.ty = self.rand_point(self.cursor if self.move == "follow" else None)
        elif state == "zoomies":
            p.spin = 0.0
            p.say("!!!" if p.kind == "dog" else "!!", 1.2)
        elif state == "bark":
            p.say(random.choice(p.info["says"]))
        elif state == "beg":
            p.say(p.info["food"] + "?", 3)
        elif state == "bath":
            p.prop, p.prop_x, p.prop_y = "spring", p.x, p.y
            p.say("♨ ahh…", 2.5)
        elif state == "eat":
            p.prop, p.food = "bowl", 1.0
            p.view = "side"
            p.prop_x, p.prop_y = p.x + p.face * 15 * self.px, p.y
        elif state == "bow":
            p.say("~stretch~", 1.6)
        elif state == "yawn":
            p.say("*yawn*", 1.6)
        elif state == "greet":
            others = [o for o in self.pets.values() if o is not p and o.state not in ("held", "zoomies")]
            if not others:
                return self.start(p, "idle")
            p.greet_with = random.choice(others).key
        elif state == "sleep":
            p.say("z", 1.0)

    def interact(self, p, action):
        st = p.stats
        if p.state == "held":
            return
        if action == "pet":
            st["happy"] = min(100, st["happy"] + 6)
            st["pets"] += 1
            for _ in range(3):
                p.particle("heart", random.uniform(-10, 10), -22 * self.px, random.uniform(-15, 15), random.uniform(-45, -30), 1.4)
            if p.state == "sleep":
                p.say("…zz? ❤")
                return
            p.say(random.choice(["❤", p.name + " ❤", random.choice(p.info["says"])]))
            self.start(p, "happy")
            p.vz = 150 if p.kind != "capy" else 70
        elif action == "trick":
            st["happy"] = min(100, st["happy"] + 4)
            if p.kind == "dog":
                self.start(p, "zoomies")
                p.say("Spin!", 1.4)
            elif p.kind == "cat":
                self.start(p, "bow")
            else:
                self.start(p, "yawn")
        elif action == "feed":
            self.start(p, "eat")
            st["fed"] += 1
        elif action == "treat":
            st["hunger"] = max(0, st["hunger"] - 10)
            st["happy"] = min(100, st["happy"] + 8)
            p.say(p.info["treat"] + " " + {"dog": "Yum!", "cat": "Nyom", "capy": "…nice"}[p.kind])
            self.start(p, "happy")
            p.vz = 120 if p.kind != "capy" else 60
        elif action == "play":
            self.throw(p)
            st["played"] += 1
        elif action == "nap":
            self.start(p, "sleep", 45)
        elif action == "wake":
            self.start(p, "sitfront")
            p.say("*yawn*")
        elif action == "bath":
            self.start(p, "bath")
        elif action == "zoomies":
            self.start(p, "zoomies")
        elif action == "call":
            for o in self.pets.values():
                if o is not p and o.state != "held":
                    self.start(o, "come")
                    o.tx = p.x + random.choice((-1, 1)) * random.uniform(40, 70) * self.px / 3
                    o.ty = p.y + random.uniform(-15, 15)
                    o.say("!", 1.2)
            p.say("Friends!")
        elif action == "brush":
            st["happy"] = min(100, st["happy"] + 1.5)
            p.particle("sparkle", random.uniform(-14, 14), -random.uniform(8, 20) * self.px, 0, -20, 0.8)
            if p.state not in ("sleep", "happy") and random.random() < 0.15:
                p.say({"dog": "*happy pant*", "cat": "Purrrr…", "capy": "*melts*"}[p.kind])

    def throw(self, p):
        ang = random.uniform(0, 2 * math.pi)
        if self.move == "bottom":
            ang = 0 if p.x < self.SW / 2 else math.pi
        sp = random.uniform(420, 620)
        self.ball = Ball(p.info["toy"], p.x, p.y - 4, math.cos(ang) * sp, math.sin(ang) * sp * (self.move != "bottom"))
        p.say({"dog": "BALL!", "cat": "!!", "capy": "…ball?"}[p.kind], 1.5)
        for o in self.pets.values():
            if o.state == "held" or o.ride_on:
                continue
            if o is p or o.kind == "dog" or random.random() < 0.5:
                self.start(o, "chase")

    # ---------------------------------------------------------------- movement
    def step_to(self, p, tx, ty, speed, dt):
        dx, dy = tx - p.x, ty - p.y
        d = math.hypot(dx, dy)
        if d < 3:
            p.x, p.y = tx, ty
            return True
        stp = min(d, speed * dt)
        p.x += dx / d * stp
        p.y += dy / d * stp
        if abs(dy) > abs(dx) * 1.15 and self.move != "bottom":
            p.view = "front" if dy > 0 else "back"
        else:
            p.view = "side"
            p.face = 1 if dx > 0 else -1
        p.moving = True
        p.anim += dt * speed / 22
        return False

    def update(self, dt, now):
        hour = time.localtime().tm_hour
        self.night = hour >= 23 or hour < 6
        busy = False
        cursor_active = now - self.cursor_moved < 2.5
        for p in self.pets.values():
            st = p.stats
            p.t += dt
            p.moving = False
            st["hunger"] = min(100, st["hunger"] + dt * 0.006)
            st["happy"] = max(0, st["happy"] - dt * 0.004)
            if p.state in ("sleep", "lie", "bath"):
                st["energy"] = min(100, st["energy"] + dt * (0.6 if p.state == "sleep" else 0.08))
            elif p.state in ("zoomies", "chase", "fetch"):
                st["energy"] = max(0, st["energy"] - dt * 0.1)
            else:
                st["energy"] = max(0, st["energy"] - dt * 0.003)
            if now > p.blink_at:
                p.blinking, p.blink_at = 0.15, now + random.uniform(2, 6)
            p.blinking = max(0.0, p.blinking - dt)
            p.timer -= dt
            if p.z > 0 or p.vz:
                p.vz -= 900 * dt
                p.z = max(0.0, p.z + p.vz * dt)
                if p.z == 0:
                    p.vz = 0
                busy = True
            if p.state == "held":
                busy = True
                continue

            # ---- follow the cursor
            if self.move == "follow" and cursor_active and p.state not in (
                    "eat", "bath", "ride", "chase", "fetch", "zoomies", "happy", "follow", "come", "bow", "yawn"):
                sx, sy = self.slot(p)
                if p.state == "sleep":
                    if math.hypot(self.cursor[0] - p.x, self.cursor[1] - p.y) < 110:
                        self.start(p, "follow")
                        p.say("!? ❤", 1.2)
                elif math.hypot(sx - p.x, sy - p.y) > 34:
                    self.start(p, "follow")

            s = p.state
            if s in ("walk", "follow", "come", "greet", "chase", "fetch"):
                spd = p.info["speed"]
                tx, ty = p.tx, p.ty
                if s == "follow":
                    tx, ty = self.slot(p)
                    d = math.hypot(tx - p.x, ty - p.y)
                    spd = p.info["run"] if d > 220 else p.info["speed"] * 1.3
                elif s == "chase":
                    if not self.ball or self.ball.held_by:
                        self.start(p, "sitfront")
                        continue
                    tx, ty, spd = self.ball.x, self.ball.y, p.info["run"]
                elif s == "fetch":
                    if self.move == "follow":
                        tx, ty = self.slot(p)
                    spd = p.info["run"] * 0.8
                elif s == "greet":
                    o = self.pets.get(p.greet_with)
                    if not o:
                        self.start(p, "idle")
                        continue
                    side = 1 if p.x < o.x else -1
                    tx, ty = o.x - side * 20 * self.px, o.y + 2
                elif s == "come":
                    spd = p.info["speed"] * 1.6
                arrived = self.step_to(p, tx, ty, spd * (self.px / 3), dt)
                busy = True
                if arrived:
                    self.arrive(p, s)
                elif p.timer <= 0:
                    self.start(p, "idle")
            elif s == "ride":
                capy = self.pets.get("yuzu")
                if not capy or capy.state in ("held", "bath", "follow", "walk", "chase", "come"):
                    if p.ride_on:
                        p.ride_on = None
                        p.vz = 160
                    self.start(p, "idle")
                    continue
                if p.ride_on is None:
                    if self.step_to(p, capy.x, capy.y + 1, p.info["speed"] * 1.4 * self.px / 3, dt):
                        p.ride_on = "yuzu"
                        p.vz = 200
                        p.say("*hop*", 1.2)
                        capy.say("…", 1.5)
                        self.start(capy, "lie", 40)
                    busy = True
                else:
                    p.x, p.y, p.face, p.view = capy.x - capy.face * 2 * self.px, capy.y + 1, capy.face, "side"
                    if p.timer <= 0:
                        p.ride_on = None
                        p.y = capy.y + 8 * self.px
                        p.vz = 160
                        self.start(p, "sitfront")
            elif s == "zoomies":
                p.view = "top"
                p.spin += dt * (11 if p.kind == "dog" else 9)
                r = 2 * self.px
                p.x += math.cos(p.spin) * r * dt * 6
                p.y += math.sin(p.spin) * r * dt * 6
                busy = True
                if p.timer <= 0:
                    self.start(p, "sitfront")
                    p.say({"dog": "*pant pant*", "cat": "…what?"}.get(p.kind, "…"), 1.6)
            elif s == "happy":
                if p.kind == "dog" and p.z == 0 and p.timer > 0.6 and random.random() < dt * 2:
                    p.vz = 120
                busy = True
                if p.timer <= 0:
                    self.start(p, "sitfront")
            elif s == "eat":
                p.food = max(0.0, p.timer / 4.5)
                if random.random() < dt * 4:
                    p.particle("crumb", p.prop_x - p.x + random.uniform(-6, 6), -6 * self.px, random.uniform(-30, 30), -40, 0.5)
                st["hunger"] = max(0, st["hunger"] - dt * 12)
                busy = True
                if p.timer <= 0:
                    p.say(random.choice(["Yum!", "Burp", "❤"]))
                    st["happy"] = min(100, st["happy"] + 6)
                    self.start(p, "happy")
            elif s == "sleep":
                if random.random() < dt * 0.6:
                    p.particle("z", p.face * 8 * self.px, -14 * self.px, p.face * 8, -18, 2.2)
                if p.timer <= 0:
                    if st["energy"] > 50:
                        self.start(p, "sitfront")
                        p.say("*yawn*", 1.5)
                    else:
                        p.timer = 20
            elif s == "bath":
                if random.random() < dt * 2.5:
                    p.particle("steam", random.uniform(-30, 30), -4 * self.px, random.uniform(-4, 4), -14, 2.4)
                st["happy"] = min(100, st["happy"] + dt * 0.4)
                if p.timer <= 0:
                    self.start(p, "sitfront")
                    p.say("*refreshed*", 1.6)
            elif p.timer <= 0:
                if s in ("beg", "bark", "bow", "yawn"):
                    self.start(p, "sitfront")
                else:
                    self.start(p, self.choose(p))

            self.clamp(p)
            if p.parts:
                for q in p.parts:
                    q[1] += q[3] * dt
                    q[2] += q[4] * dt
                    if q[0] == "crumb":
                        q[4] += 300 * dt
                    q[5] -= dt
                p.parts = [q for q in p.parts if q[5] > 0]
                busy = True
            if p.bubble_until > now:
                busy = True

        b = self.ball
        if b:
            if b.held_by:
                h = self.pets.get(b.held_by)
                if not h:
                    self.ball = None
                else:
                    b.x, b.y, b.z = h.x + h.face * 9 * self.px * (h.view == "side"), h.y - 1, 9 * self.px
            else:
                b.x += b.vx * dt
                b.y += b.vy * dt
                fr = 0.985 ** (dt * 60)
                b.vx *= fr
                b.vy *= fr
                b.vz -= 700 * dt
                b.z += b.vz * dt
                if b.z < 0:
                    b.z = 0
                    b.vz = -b.vz * 0.5 if abs(b.vz) > 80 else 0
                if b.x < 10 or b.x > self.SW - 10:
                    b.vx = -b.vx * 0.7
                    b.x = min(max(b.x, 10), self.SW - 10)
                if b.y < self.top + 30 or b.y > self.SH - 6:
                    b.vy = -b.vy * 0.7
                    b.y = min(max(b.y, self.top + 30), self.SH - 6)
                if math.hypot(b.vx, b.vy) < 8 and b.z == 0:
                    b.vx = b.vy = 0
                    b.rest += dt
                    if b.rest > 30:
                        self.ball = None
                else:
                    b.rest = 0
                    busy = True
        if self.menu and now > self.menu[2]:
            self.menu = None
        return busy

    def arrive(self, p, s):
        st = p.stats
        if s == "chase":
            self.catch_ball(p)
        elif s == "fetch":
            b = self.ball
            if b and b.held_by == p.key:
                b.held_by = None
                b.x, b.y, b.vx, b.vy, b.z, b.vz = p.x + p.face * 12, p.y + 4, 0, 0, 0, 0
            p.say(random.choice(["Again?", "Again! ❤", "*drops ball*"]), 2)
            st["happy"] = min(100, st["happy"] + 8)
            self.start(p, "sitfront")
        elif s == "greet":
            o = self.pets.get(p.greet_with)
            if o:
                p.face, p.view = (1 if o.x > p.x else -1), "side"
                if o.state in ("idle", "sit", "walk", "lie", "sitfront"):
                    self.start(o, "sit")
                    o.face, o.view = -p.face, "side"
                line = {("dog", "cat"): "*sniff sniff*", ("cat", "dog"): "Hss… jk ❤",
                        ("cat", "capy"): "Mrrp ❤", ("capy", "cat"): "…friend.",
                        ("dog", "capy"): "*boop*", ("capy", "dog"): "*boop*"}
                p.say(line.get((p.kind, o.kind), "Hi!"), 2.2)
                p.particle("heart", (o.x - p.x) / 2, -20 * self.px, 0, -30, 1.3)
                st["happy"] = min(100, st["happy"] + 3)
            self.start(p, "sit")
        elif s == "follow":
            self.start(p, "sitfront")
            p.view = "front"
            if random.random() < 0.25:
                p.say(random.choice(["❤", "*wag*", "Hi!"]) if p.kind == "dog" else random.choice(["Mrrp", "❤", "…"]), 1.4)
        else:
            self.start(p, "sitfront" if s == "come" else "idle")

    def catch_ball(self, p):
        b = self.ball
        if not b or b.held_by:
            self.start(p, "sitfront")
            return
        if math.hypot(b.vx, b.vy) > 70:
            p.timer = max(p.timer, 3)
            return
        b.held_by = p.key
        p.stats["happy"] = min(100, p.stats["happy"] + 10)
        p.stats["played"] += 1
        for o in self.pets.values():
            if o is not p and o.state == "chase":
                self.start(o, "sitfront")
                o.say(random.choice(["aww", "…", "next time!"]), 1.4)
        if p.kind == "dog":
            p.say("Got it!", 1.4)
            self.start(p, "fetch")
            if self.move != "follow":
                p.tx, p.ty = self.rand_point()
        else:
            p.say("Mine.", 1.4)
            b.held_by = None
            self.start(p, "happy")

    # ---------------------------------------------------------------- what to draw
    def look(self, p):
        """-> (view, pose, frame, angle)"""
        s, k = p.state, p.kind
        fr = int(p.anim) % 4
        wag = int(p.t * (8 if s in ("happy", "sitfront", "beg") else 2)) % 2
        if s == "held":
            return "front", "walk", int(p.t * 6) % 2, 0
        if s == "zoomies":
            return "top", "stand", 0, p.spin
        if s == "sleep":
            if k == "capy":
                return "side", "sleep", 0, 0
            return "top", "sleep", 0, 0.6 if p.face > 0 else 3.6
        if p.ride_on:
            return "side", "lie", 0, 0
        if p.moving:
            if p.view == "side":
                return "side", "walk", fr, 0
            return p.view, "walk", fr % 2, 0
        if s in ("sitfront", "beg", "happy") or (s == "idle" and p.view == "front"):
            pose = "happy" if s in ("happy", "beg") else ("blink" if p.blinking > 0 else "sit")
            if k == "capy" and pose == "happy":
                pose = "sit"
            return "front", pose, wag, 0
        if s == "yawn":
            return "front", "yawn", 0, 0
        if s == "eat":
            return "side", "stand", 0, 0
        if s in ("lie", "bath"):
            return "side", "lie", 0, 0
        if s == "bow":
            return "side", "bow" if k == "cat" else "happy", wag, 0
        if s == "bark":
            return "side", "happy", int(p.t * 8) % 2, 0
        if s == "sit":
            return "side", "sit", wag, 0
        return "side", "stand", int(p.t * 1.5) % 2, 0


# =============================================================================== state io
def load_state(world, keys):
    try:
        data = json.load(open(STATE))
    except (OSError, ValueError):
        return
    for k in keys:
        p = world.pets.get(k)
        if p and k in data:
            p.stats.update({kk: v for kk, v in data[k].items() if kk in p.stats})
            away = max(0, time.time() - data[k].get("saved", time.time()))
            p.stats["hunger"] = min(100, p.stats["hunger"] + away / 3600 * 6)


def save_state(world):
    try:
        data = json.load(open(STATE))
    except (OSError, ValueError):
        data = {}
    for k, p in world.pets.items():
        data[k] = {**{kk: round(v, 1) if isinstance(v, float) else v for kk, v in p.stats.items()},
                   "saved": time.time()}
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = STATE + ".tmp"
    json.dump(data, open(tmp, "w"))
    os.replace(tmp, STATE)


# =============================================================================== app
def main():
    os.environ.setdefault("GSK_RENDERER", "cairo")   # software rendering: half the memory of GL for tiny windows
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk4LayerShell", "1.0")
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo
    from gi.repository import Gtk4LayerShell as LS
    import cairo
    import socket
    import signal
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import pixelart as PA

    try:
        old = int(open(PIDF).read())
        if old != os.getpid() and os.path.exists(f"/proc/{old}") and b"pets.py" in open(f"/proc/{old}/cmdline", "rb").read():
            return 0
    except (OSError, ValueError):
        pass
    open(PIDF, "w").write(str(os.getpid()))

    world = World()
    loop = GLib.MainLoop()
    S = {"visible": True, "gaming": os.path.exists(GAMING_FLAG) and not IGNORE_GAMING, "fs_game": False,
         "last": time.monotonic(), "rate": 0, "timer": 0, "press": None, "drag": None,
         "last_click": (0.0, None), "click_timer": 0}
    WW, WH = 300, 200                  # each pet's window (logical px, multiples of 4); only the pet takes clicks
    windows = {}
    ball_win = {}

    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    hypr = os.path.join(RUN, "hypr", sig or "")

    def hypr_req(cmd):
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(0.3)
            s.connect(os.path.join(hypr, ".socket.sock"))
            s.sendall(cmd.encode())
            out = b""
            while chunk := s.recv(65536):
                out += chunk
            s.close()
            return json.loads(out or b"{}")
        except (OSError, ValueError):
            return {}

    if sig:
        mons = hypr_req("j/monitors") or []
        mon = next((m for m in mons if m.get("focused")), mons[0] if mons else None)
        if mon:
            world.SW = int(round(mon["width"] / mon["scale"]))
            world.SH = int(round(mon["height"] / mon["scale"]))
            world.top = (mon.get("reserved") or [0, 40])[1]
            world.dscale = float(mon.get("scale", 1.0))
    STEP = position_step(world.dscale)

    def quit_app():
        loop.quit()

    # ------------------------------------------------------------ windows
    prov = Gtk.CssProvider()
    prov.load_from_string("window.pets, window.pets * { background: transparent; box-shadow: none; }")
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def make_layer(w, h):
        win = Gtk.Window(title="Desktop pet", decorated=False)
        win.add_css_class("pets")
        win.set_default_size(w, h)
        LS.init_for_window(win)
        LS.set_namespace(win, "desktop-pets")
        LS.set_layer(win, LS.Layer.OVERLAY)
        LS.set_keyboard_mode(win, LS.KeyboardMode.NONE)
        LS.set_anchor(win, LS.Edge.TOP, True)
        LS.set_anchor(win, LS.Edge.LEFT, True)
        LS.set_exclusive_zone(win, -1)
        area = Gtk.DrawingArea()
        area.set_size_request(w, h)
        win.set_child(area)
        return win, area

    def place(rec, x, y, w, h):
        nx = int(min(max(x, 0), world.SW - w)) // STEP * STEP     # whole device pixels: keeps pixels crisp
        ny = int(min(max(y, 0), world.SH - h)) // STEP * STEP
        if (nx, ny) != (rec["x"], rec["y"]):
            LS.set_margin(rec["win"], LS.Edge.LEFT, nx)
            LS.set_margin(rec["win"], LS.Edge.TOP, ny)
            rec["x"], rec["y"] = nx, ny

    def set_region(rec, rects):
        surf = rec["win"].get_surface()
        if surf is None:
            return
        key = tuple(tuple(int(v) // 4 for v in r) for r in rects)
        if key == rec.get("region"):
            return
        rec["region"] = key
        surf.set_input_region(cairo.Region([cairo.RectangleInt(int(x), int(y), max(1, int(w)), max(1, int(h)))
                                            for x, y, w, h in rects]))

    def add_pet_window(key):
        win, area = make_layer(WW, WH)
        rec = {"win": win, "area": area, "x": -1, "y": -1, "region": None, "key": key, "sprite": (0, 0, 0, 0),
               "menu_hits": []}
        area.set_draw_func(lambda a, cr, w, h, r=rec: draw_pet_window(cr, r))
        click = Gtk.GestureClick(button=0)
        click.connect("pressed", lambda g, n, x, y, r=rec: on_press(g, r, x, y))
        click.connect("released", lambda g, n, x, y, r=rec: on_release(r, x, y))
        area.add_controller(click)
        mo = Gtk.EventControllerMotion()
        mo.connect("leave", lambda c, r=rec: set_hover(r, False))
        mo.connect("motion", lambda c, x, y, r=rec: on_motion(r, x, y))
        area.add_controller(mo)
        sc = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        sc.connect("scroll", lambda c, dx, dy, r=rec: on_scroll(r))
        area.add_controller(sc)
        windows[key] = rec
        p = world.pets[key]
        place(rec, p.x - WW / 2, p.y - WH + 30, WW, WH)
        set_region(rec, [(0, 0, 1, 1)])
        if S["visible"]:
            win.present()
        return rec

    def ensure_ball_window():
        if not ball_win:
            win, area = make_layer(44, 44)
            ball_win.update({"win": win, "area": area, "x": -1, "y": -1, "region": None})
            area.set_draw_func(lambda a, cr, w, h: draw_ball_window(cr))
            click = Gtk.GestureClick(button=0)
            click.connect("pressed", lambda *a: kick_ball())
            area.add_controller(click)
        return ball_win

    # ------------------------------------------------------------ drawing
    pango_font = Pango.FontDescription.from_string("Inter Bold 9")
    emoji_font = Pango.FontDescription.from_string("Noto Color Emoji 14")
    small_font = Pango.FontDescription.from_string("Inter Bold 7")

    def text_layout(cr, text, font):
        lay = PangoCairo.create_layout(cr)
        lay.set_font_description(font)
        lay.set_text(text, -1)
        return lay

    def bubble(cr, cx, top, text):
        lay = text_layout(cr, text, pango_font)
        tw, th = lay.get_pixel_size()
        w, h = tw + 14, th + 6
        x = min(max(cx - w / 2, 2), WW - w - 2)
        y = max(2, top - h - 6)
        s = 2
        cr.set_source_rgba(0.08, 0.06, 0.08, 0.9)
        cr.rectangle(round(x), round(y + s), w, h - 2 * s)
        cr.rectangle(round(x + s), round(y), w - 2 * s, h)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.rectangle(round(x + s), round(y + s), w - 2 * s, h - 2 * s)
        cr.fill()
        tx = round(min(max(cx, x + 8), x + w - 8))
        for i in range(3):
            cr.rectangle(tx - (2 - i) * s, round(y + h - s + i * s), (5 - 2 * i) * s, s)
        cr.fill()
        cr.set_source_rgb(0.14, 0.11, 0.13)
        cr.move_to(round(x + 7), round(y + 3))
        PangoCairo.show_layout(cr, lay)

    def draw_menu(cr, cx, top, p, rec):
        items = menu_items(p)
        bw = 38
        total = len(items) * bw + 8
        x0 = min(max(cx - total / 2, 2), WW - total - 2)
        y0 = max(2, top - 58)
        cr.set_source_rgba(0.09, 0.09, 0.12, 0.94)
        cr.rectangle(round(x0), round(y0 + 3), total, 46)
        cr.rectangle(round(x0 + 3), round(y0), total - 6, 52)
        cr.fill()
        hits = []
        for i, (act, icon, label) in enumerate(items):
            bx = x0 + 4 + i * bw
            hits.append((bx, y0, bw, 52, act))
            lay = text_layout(cr, icon, emoji_font)
            tw, th = lay.get_pixel_size()
            cr.move_to(round(bx + (bw - tw) / 2), round(y0 + 5))
            PangoCairo.show_layout(cr, lay)
            lay = text_layout(cr, label, small_font)
            tw, th = lay.get_pixel_size()
            cr.set_source_rgba(1, 1, 1, 0.88)
            cr.move_to(round(bx + (bw - tw) / 2), round(y0 + 35))
            PangoCairo.show_layout(cr, lay)
        rec["menu_hits"] = hits
        return (x0, y0, total, 52)

    def draw_pet_window(cr, rec):
        p = world.pets.get(rec["key"])
        if p is None:
            return
        now = time.monotonic()
        ox, oy = rec["x"], rec["y"]
        lx, ly = p.x - ox, p.y - oy
        px = world.px
        if p.prop == "bowl":
            draw_bowl(cr, p.prop_x - ox, p.prop_y - oy, px, p.food)
        if p.prop == "spring":
            draw_spring(cr, p.prop_x - ox, p.prop_y - oy + 2 * px, px, p.t)
        view, pose, frame, angle = world.look(p)
        if not p.ride_on and view != "top":
            cr.set_source_rgba(0, 0, 0, 0.18)
            cr.rectangle(round(lx - 7 * px), round(ly - px), 14 * px, 2 * px)
            cr.fill()
        ay = ly - p.z - (12 * px if view == "top" else 0)
        if p.ride_on:
            capy = world.pets.get(p.ride_on)
            ay = ly - (8 * px if capy and capy.state in ("lie", "sleep") else 12 * px)
        if p.state == "bath":
            ay += 3 * px
        w, h, aox, aoy = PA.draw(cr, p.key, view, pose, frame, p.face, lx, ay, px, angle, dscale=world.dscale)
        sx, sy = lx - aox, ay - aoy
        rec["sprite"] = (sx, sy, w, h)
        if p.prop == "spring":
            draw_spring(cr, p.prop_x - ox, p.prop_y - oy + 2 * px, px, p.t, front=True)
        for kind, x, y, vx, vy, life, mx in p.parts:
            a = max(0.0, min(1.0, life / mx * 1.5))
            X, Y = x - ox, y - oy
            sp = max(2, px - 1)
            if kind == "heart":
                heart(cr, X, Y, sp, a)
            elif kind == "sparkle":
                sparkle(cr, X, Y, sp, a)
            elif kind == "crumb":
                cr.set_source_rgba(0.6, 0.36, 0.2, a)
                cr.rectangle(round(X), round(Y), px, px)
                cr.fill()
            elif kind == "steam":
                cr.set_source_rgba(1, 1, 1, 0.4 * a)
                r = round(2 + (mx - life) * 1.5) * px
                cr.rectangle(round(X - r / 2), round(Y - r / 2), r, r)
                cr.fill()
            elif kind == "z":
                cr.set_source_rgba(0.85, 0.9, 1, a)
                for (i, j) in ((0, 0), (1, 0), (2, 0), (1, 1), (0, 2), (1, 2), (2, 2)):
                    cr.rectangle(round(X + i * sp), round(Y + j * sp), sp, sp)
                cr.fill()
        # the sprite grids have empty margins: trim the click area to the visible body
        rects = [(sx + w * 0.18, sy + h * 0.18, w * 0.64, h * 0.82)]
        top = sy + h * 0.12
        if world.menu and world.menu[0] == p.key:
            rects.append(draw_menu(cr, lx, top, p, rec))
        else:
            rec["menu_hits"] = []
            text = p.bubble if p.bubble_until > now else (p.name if p.hover else "")
            if text:
                bubble(cr, lx, top, text)
        set_region(rec, rects)

    def draw_ball_window(cr):
        b = world.ball
        if not b or b.held_by:
            return
        s = max(2, world.px - 1)
        cr.set_source_rgba(0, 0, 0, 0.18)
        cr.rectangle(22 - 3 * s, 36, 6 * s, s)
        cr.fill()
        draw_ball(cr, b.kind, 22, 32 - min(b.z * 0.5, 16) - 2 * s, s)

    # ------------------------------------------------------------ menu / input
    def menu_items(p):
        k = p.kind
        items = [("feed", p.info["food"], "Feed"), ("play", p.info["toy"], "Play"),
                 ("treat", p.info["treat"] if k != "cat" else "🍤", "Treat"),
                 ("wake", "☀️", "Wake") if p.state == "sleep" else ("nap", "💤", "Nap"),
                 ("zoomies", "🌀", "Zoomies") if k == "dog" else ("trick", "✨", "Trick")]
        if k == "capy":
            items.append(("bath", "♨️", "Spa"))
        if len(world.pets) > 1:
            items.append(("call", "📣", "Call all"))
        return items

    def wake_fast():
        if S["rate"] != 33 and S["visible"]:
            run_loop(True)

    def in_sprite(rec, x, y):
        sx, sy, w, h = rec["sprite"]
        return sx + w * 0.15 <= x <= sx + w * 0.85 and sy + h * 0.15 <= y <= sy + h

    def on_press(g, rec, x, y):
        btn = g.get_current_button()
        p = world.pets.get(rec["key"])
        if not p:
            return
        for bx, by, bw, bh, act in rec.get("menu_hits", []):
            if bx <= x <= bx + bw and by <= y <= by + bh:
                world.menu = None
                world.interact(p, act)
                wake_fast()
                return
        if not in_sprite(rec, x, y):
            world.menu = None
            return
        if btn == 3:
            world.menu = None if world.menu and world.menu[0] == p.key else (p.key, None, time.monotonic() + 8)
            wake_fast()
            return
        S["press"] = (p.key, x + rec["x"], y + rec["y"])
        wake_fast()

    def on_motion(rec, x, y):
        pr = S["press"]
        if pr and S["drag"] is None and math.hypot(x + rec["x"] - pr[1], y + rec["y"] - pr[2]) > 6:
            p = world.pets.get(pr[0])
            if p:
                S["drag"] = p.key
                p.ride_on = None
                world.start(p, "held")
                p.say(random.choice(["!!", "Wheee", "Up we go!"]) if p.kind != "capy" else "…", 1.5)
                if world.ball and world.ball.held_by == p.key:
                    world.ball.held_by = None
        if not S["drag"]:
            hov = in_sprite(rec, x, y)
            p = world.pets.get(rec["key"])
            if p and p.hover != hov:
                p.hover = hov
                rec["win"].set_cursor(Gdk.Cursor.new_from_name("pointer") if hov else None)
                wake_fast()

    def set_hover(rec, on):
        p = world.pets.get(rec["key"])
        if p and not on:
            p.hover = False

    def on_release(rec, x, y):
        pr = S["press"]
        S["press"] = None
        if S["drag"]:
            p = world.pets.get(S["drag"])
            S["drag"] = None
            if p:
                p.z, p.vz = 8 * world.px, 0
                world.start(p, "sitfront" if world.move != "bottom" else "idle", 3)
                p.say({"dog": "*shakes*", "cat": "*lands on feet*", "capy": "…"}[p.kind], 1.4)
                world.cursor_moved = 0      # don't run straight back to the cursor
            return
        if not pr:
            return
        p = world.pets.get(pr[0])
        if not p:
            return
        last_t, last_k = S["last_click"]
        now = time.monotonic()
        if last_k == p.key and now - last_t < 0.35:
            S["last_click"] = (0.0, None)
            if S["click_timer"]:
                GLib.source_remove(S["click_timer"])
                S["click_timer"] = 0
            world.interact(p, "trick")
        else:
            S["last_click"] = (now, p.key)

            def single():
                S["click_timer"] = 0
                if S["last_click"][1] == p.key:
                    world.interact(p, "pet")
                    wake_fast()
                return False
            S["click_timer"] = GLib.timeout_add(300, single)
        wake_fast()

    def on_scroll(rec):
        p = world.pets.get(rec["key"])
        if p and p.hover:
            world.interact(p, "brush")
            wake_fast()
        return True

    def kick_ball():
        b = world.ball
        if not b:
            return
        cx, cy = world.cursor
        ang = math.atan2(b.y - cy, b.x - cx) + random.uniform(-0.5, 0.5)
        sp = random.uniform(420, 600)
        b.vx, b.vy, b.vz = math.cos(ang) * sp, math.sin(ang) * sp * (world.move != "bottom"), 160
        for o in world.pets.values():
            if o.state not in ("held", "sleep") and not o.ride_on:
                world.start(o, "chase")
        wake_fast()

    # ------------------------------------------------------------ config
    def apply_conf():
        c = load_conf()
        on = {k: v for k, v in c["pets"].items() if v.get("on")} if c.get("enabled", True) else {}
        if not on:
            save_state(world)
            quit_app()
            return
        world.px = pixel_size(float(c.get("size", 1.3)), world.dscale)
        world.move = c.get("move") if c.get("move") in ("follow", "roam", "bottom") else "follow"
        for k in list(world.pets):
            if k not in on:
                del world.pets[k]
                rec = windows.pop(k, None)
                if rec:
                    rec["win"].destroy()
        new = []
        for k in ORDER:
            if k not in on:
                continue
            name = on[k].get("name") or k.title()
            if k in world.pets:
                world.pets[k].name = name
                continue
            pet = Pet(k, name, *world.cursor)
            if world.move == "follow":
                pet.x, pet.y = world.slot(pet)
            else:
                pet.x, pet.y = world.rand_point()
            pet.x += random.uniform(-40, 40)
            world.clamp(pet)
            world.pets[k] = pet
            new.append(k)
        if new:
            load_state(world, new)
            for k in list(windows):          # rebuild in stacking order (Mochi above Yuzu)
                windows.pop(k)["win"].destroy()
            for k in ORDER:
                if k in world.pets:
                    add_pet_window(k)
            for k in new:
                world.pets[k].say(random.choice(["Hi!", "❤", world.pets[k].name + "!"]), 1.8)

    # ------------------------------------------------------------ main loop
    def poll_cursor(now):
        if not sig:
            return
        c = hypr_req("j/cursorpos")
        if "x" in c:
            pos = (float(c["x"]), float(c["y"]))
            if math.hypot(pos[0] - world.cursor[0], pos[1] - world.cursor[1]) > 3:
                world.cursor_moved = now
            world.cursor = pos

    def tick():
        now = time.monotonic()
        dt = min(0.1, now - S["last"])
        S["last"] = now
        if S["drag"] or world.move == "follow":
            poll_cursor(now)
        if S["drag"]:
            p = world.pets.get(S["drag"])
            if p:
                p.x, p.y, p.z = world.cursor[0], world.cursor[1] + 14 * world.px, 0
        busy = world.update(dt, now) or S["drag"] is not None or world.menu is not None
        for k, rec in windows.items():
            p = world.pets.get(k)
            if p:
                place(rec, p.x - WW / 2, p.y - WH + 30, WW, WH)
                rec["area"].queue_draw()
        b = world.ball
        if b and not b.held_by and S["visible"]:
            bw = ensure_ball_window()
            place(bw, b.x - 22, b.y - 38, 44, 44)
            if not bw["win"].get_visible():
                bw["win"].present()
            bw["area"].queue_draw()
        elif ball_win and ball_win["win"].get_visible():
            ball_win["win"].set_visible(False)
        want = 33 if busy else (100 if world.move == "follow" else 160)
        if want != S["rate"]:
            S["rate"] = want
            S["timer"] = GLib.timeout_add(want, tick)
            return False
        return True

    def run_loop(on):
        if S["timer"]:
            GLib.source_remove(S["timer"])
            S["timer"] = 0
        S["rate"] = 0
        if on:
            S["last"] = time.monotonic()
            S["rate"] = 33
            S["timer"] = GLib.timeout_add(33, tick)

    def refresh_visibility():
        show = not S["gaming"] and not S["fs_game"]
        if show == S["visible"]:
            return
        S["visible"] = show
        for rec in windows.values():
            rec["win"].set_visible(show)
            rec["region"] = None
        if ball_win:
            ball_win["win"].set_visible(show and world.ball is not None)
        run_loop(show)

    # ------------------------------------------------------------ watchers (inotify + Hyprland events, no polling)
    conf_mon = Gio.File.new_for_path(CONF).monitor_file(Gio.FileMonitorFlags.NONE, None)
    conf_mon.connect("changed", lambda *_: GLib.timeout_add(150, lambda: (apply_conf(), False)[1]))
    os.makedirs(CACHE, exist_ok=True)
    flag_mon = Gio.File.new_for_path(GAMING_FLAG).monitor_file(Gio.FileMonitorFlags.NONE, None)

    def on_flag(*_):
        S["gaming"] = os.path.exists(GAMING_FLAG) and not IGNORE_GAMING
        refresh_visibility()
    flag_mon.connect("changed", on_flag)
    GAME_RE = ("steam_app_", "gamescope", ".exe", "wine", "lutris-game", "heroic-game", "umu", "proton")

    def check_fullscreen():
        w = hypr_req("j/activewindow")
        cls = (w.get("class") or "").lower()
        S["fs_game"] = bool(w.get("fullscreen")) and any(g in cls for g in GAME_RE)
        refresh_visibility()
        return False

    if sig:
        try:
            ev = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            ev.connect(os.path.join(hypr, ".socket2.sock"))
            ev.setblocking(False)
            buf = [b""]

            def on_event(fd, cond):
                try:
                    data = ev.recv(65536)
                except BlockingIOError:
                    return True
                if not data:
                    return False
                buf[0] += data
                *lines, buf[0] = buf[0].split(b"\n")
                if any(ln.startswith((b"fullscreen>>", b"activewindowv2>>", b"closewindow>>")) for ln in lines):
                    GLib.timeout_add(120, check_fullscreen)
                return True
            GLib.io_add_watch(ev.fileno(), GLib.PRIORITY_LOW, GLib.IO_IN | GLib.IO_HUP, on_event)
        except OSError:
            pass

    GLib.timeout_add_seconds(60, lambda: (save_state(world), True)[1])
    try:
        from gi.repository import GLibUnix
        for sg in (signal.SIGTERM, signal.SIGINT):
            GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sg, lambda *_: (quit_app(), False)[1])
    except (ImportError, ValueError):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda *_: (quit_app(), False)[1])

    try:
        poll_cursor(time.monotonic())
        S["visible"] = not S["gaming"]
        apply_conf()
        if not world.pets:
            return 0
        check_fullscreen()
        run_loop(S["visible"])
        loop.run()
    finally:
        save_state(world)
        try:
            if int(open(PIDF).read()) == os.getpid():
                os.remove(PIDF)
        except (OSError, ValueError):
            pass
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--sheet":
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import pixelart
        pixelart.sheet(sys.argv[2])
        sys.exit(0)
    sys.exit(main())
