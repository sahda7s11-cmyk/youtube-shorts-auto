"""محرك رسم ثلاثي الأبعاد بألوان فاتحة. كل جملة في episodes.json لها وصف مشهد في المفتاح view.

view = قائمة عناصر: [اسم المجسم أو المؤثر, {خصائص}]
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, S = 1080, 1100, 2
FONT_PATH = str(Path(__file__).parent / "NotoSansArabic.ttf")

BG = (214, 240, 255)
BG_BOTTOM = (255, 243, 214)
NAVY = (22, 38, 84)
WHITE = (255, 255, 255)
GREY = (150, 164, 186)
YELLOW = (255, 196, 0)
RED = (240, 64, 72)
GREEN = (24, 178, 108)
BLUE = (36, 132, 255)
ORANGE = (255, 132, 32)

COLORS = {"white": (250, 252, 255), "grey": GREY, "navy": NAVY, "yellow": YELLOW, "red": RED,
          "green": GREEN, "blue": BLUE, "orange": ORANGE, "sky": (130, 205, 255),
          "brown": (190, 130, 80), "cream": (250, 224, 170), "purple": (150, 100, 230),
          "pink": (255, 130, 170), "black": (50, 56, 72), "ice": (180, 232, 255)}

_fonts, _gradient = {}, {}


def font(size, weight="Bold"):
    key = (size, weight)
    if key not in _fonts:
        f = ImageFont.truetype(FONT_PATH, size, layout_engine=ImageFont.Layout.RAQM)
        f.set_variation_by_name(weight)
        _fonts[key] = f
    return _fonts[key]


def background(width, height):
    if (width, height) not in _gradient:
        column = Image.new("RGB", (1, height))
        for y in range(height):
            u = y / (height - 1)
            column.putpixel((0, y), tuple(int(a + (b - a) * u) for a, b in zip(BG, BG_BOTTOM)))
        _gradient[(width, height)] = column.resize((width, height))
    return _gradient[(width, height)].copy()


def ease(v):
    v = max(0.0, min(1.0, v))
    return v * v * (3 - 2 * v)


def shade(color, k):
    if k <= 1:
        return tuple(int(c * k) for c in color)
    return tuple(int(c + (255 - c) * (k - 1)) for c in color)


# ---------------------------------------------------------------
# مجسمات: قائمة (نوع، نقاط، لون). الوحدة = 100 تقريبًا، y إلى الأعلى.
# ---------------------------------------------------------------
def box(x, y, z, w, h, d, color):
    c = COLORS[color]
    p = [(x + sx * w / 2, y + sy * h / 2, z + sz * d / 2) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    faces = [(1, 5, 7, 3), (0, 2, 6, 4), (4, 6, 7, 5), (0, 1, 3, 2), (2, 3, 7, 6), (0, 4, 5, 1)]
    return [("face", [p[i] for i in f], c) for f in faces]


def cyl(x, y, z, r, h, color, top=None, n=18):
    """أسطوانة أو مخروط ناقص (top = نصف قطر القمة)."""
    c = COLORS[color]
    top = r if top is None else top
    a = [2 * math.pi * i / n for i in range(n)]
    lo = [(x + r * math.cos(t), y - h / 2, z + r * math.sin(t)) for t in a]
    hi = [(x + top * math.cos(t), y + h / 2, z + top * math.sin(t)) for t in a]
    out = [("face", [lo[i], hi[i], hi[(i + 1) % n], lo[(i + 1) % n]], c) for i in range(n)]
    return out + [("face", hi[::-1], c), ("face", lo, c)]


def ball(x, y, z, r, color):
    return [("ball", [(x, y, z), r], COLORS[color] if isinstance(color, str) else color)]


def m_box(c):
    return box(0, 0, 0, 160, 160, 160, c or "orange")


def m_ball(c):
    return ball(0, 0, 0, 80, c or "blue")


def m_cup(c):
    return cyl(0, 0, 0, 75, 200, c or "sky", 100) + cyl(0, 104, 0, 88, 8, "white")


def m_glass(c):
    return cyl(0, -20, 0, 68, 150, c or "orange", 84) + cyl(0, 80, 0, 85, 50, "ice", 92)


def m_pot(c):
    return (cyl(0, -10, 0, 130, 150, c or "grey") + cyl(0, 80, 0, 138, 26, "black") +
            cyl(0, 112, 0, 22, 40, "red") + box(-165, 10, 0, 80, 24, 30, "black") + box(165, 10, 0, 80, 24, 30, "black"))


def m_fridge(c):
    return (box(0, 0, 0, 200, 360, 150, c or "white") + box(0, 68, 76, 192, 5, 4, "grey") +
            box(62, 125, 82, 12, 70, 12, "navy") + box(62, -30, 82, 12, 100, 12, "navy"))


def m_car(c):
    out = box(0, 0, 0, 340, 75, 150, c or "red") + box(-20, 68, 0, 180, 68, 140, "sky") + box(-20, 108, 0, 190, 14, 146, c or "red")
    for x in (-105, 105):
        for z in (-70, 70):
            out += ball(x, -45, z, 42, "black") + ball(x, -45, z + (24 if z > 0 else -24), 18, "grey")
    return out


def m_house(c):
    roof = COLORS["red"]
    a, b, d, e, p, q = (-145, 60, 105), (145, 60, 105), (145, 60, -105), (-145, 60, -105), (-145, 170, 0), (145, 170, 0)
    return (box(0, -30, 0, 260, 180, 190, c or "cream") + box(0, -70, 97, 60, 100, 4, "brown") +
            box(-80, 0, 97, 55, 55, 4, "sky") + box(80, 0, 97, 55, 55, 4, "sky") +
            [("face", [a, b, q, p], roof), ("face", [e, p, q, d], roof),
             ("face", [a, p, e], roof), ("face", [b, d, q], roof)])


def m_phone(c):
    return box(0, 0, 0, 160, 300, 30, c or "black") + box(0, 0, 17, 140, 265, 4, "sky")


def m_microwave(c):
    return (box(0, 0, 0, 360, 220, 180, c or "grey") + box(-45, 0, 92, 230, 170, 5, "black") +
            box(130, 0, 92, 55, 180, 5, "white") + ball(130, -55, 98, 16, "red"))


def m_person(c):
    return (ball(0, 120, 0, 55, "cream") + cyl(0, 0, 0, 68, 150, c or "blue", 45) +
            box(-30, -130, 0, 34, 110, 40, "navy") + box(30, -130, 0, 34, 110, 40, "navy"))


def m_head(c):
    return (ball(0, 0, 0, 120, c or "cream") + ball(-42, 25, 108, 16, "navy") + ball(42, 25, 108, 16, "navy") +
            ball(0, -12, 122, 20, "brown") + box(0, -55, 108, 60, 12, 8, "red"))


def m_sun(c):
    out = ball(0, 0, 0, 80, c or "yellow")
    for i in range(8):
        a = i * math.pi / 4
        out += ball(125 * math.cos(a), 125 * math.sin(a), 0, 16, "orange")
    return out


def m_cloud(c):
    c = c or "white"
    return ball(-80, 0, 0, 60, c) + ball(0, 28, 10, 85, c) + ball(85, 0, 0, 62, c) + ball(0, -18, 40, 58, c)


def m_fan(c):
    return cyl(0, -150, 0, 90, 24, "navy") + box(0, -75, 0, 22, 150, 22, "grey") + ball(0, 30, 0, 32, c or "blue")


def m_blades(c):
    out = ball(0, 0, 0, 30, "navy")
    for k in range(3):
        a = k * 2 * math.pi / 3
        u, v = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
        pts = [(u[0] * r + v[0] * s, u[1] * r + v[1] * s, 35) for r, s in ((25, -18), (125, -55), (150, 10), (110, 45), (25, 18))]
        out.append(("face", pts, COLORS[c or "sky"]))
    return out


def m_bottle(c):
    return (cyl(0, -35, 0, 70, 200, c or "brown") + cyl(0, -35, 0, 73, 70, "red") +
            cyl(0, 92, 0, 70, 55, c or "brown", 28) + cyl(0, 143, 0, 28, 45, c or "brown") + cyl(0, 176, 0, 32, 22, "white"))


def m_tire(c):
    out = []
    for i in range(20):
        a = i * math.pi / 10
        out += ball(120 * math.cos(a), 120 * math.sin(a), 0, 40, c or "black")
    return out + ball(0, 0, 10, 55, "grey")


def m_shirt(c):
    c = c or "blue"
    return box(0, -20, 0, 160, 210, 34, c) + box(-112, 50, 0, 70, 70, 30, c) + box(112, 50, 0, 70, 70, 30, c) + ball(0, 85, 18, 30, "cream")


def m_bread(c):
    return box(0, -30, 0, 260, 110, 150, c or "brown") + ball(-75, 30, 0, 70, "cream") + ball(0, 40, 0, 78, "cream") + ball(75, 30, 0, 70, "cream")


def m_onion(c):
    return ball(0, 0, 0, 105, c or "purple") + cyl(0, 120, 0, 28, 45, "cream", 8)


def m_knife(c):
    return box(-90, 0, 0, 100, 40, 26, "brown") + box(55, 8, 0, 190, 55, 8, c or "grey")


def m_table(c):
    out = box(0, 0, 0, 420, 40, 220, c or "brown")
    for x in (-180, 180):
        for z in (-85, 85):
            out += box(x, -110, z, 30, 180, 30, c or "brown")
    return out


def m_ac(c):
    return box(0, 0, 0, 380, 120, 110, c or "white") + box(0, -38, 57, 330, 14, 4, "navy") + ball(155, 25, 60, 10, "green")


def m_headphones(c):
    out = []
    for i in range(13):
        a = math.pi * i / 12
        out += ball(150 * math.cos(a), 150 * math.sin(a), 0, 24, "black")
    return out + box(-150, -30, 0, 70, 130, 100, c or "red") + box(150, -30, 0, 70, 130, 100, c or "red")


def m_wall(c):
    return box(0, 0, 0, 40, 420, 260, c or "cream")


def m_sofa(c):
    c = c or "green"
    return box(0, -40, 0, 300, 70, 140, c) + box(0, 35, -55, 300, 90, 40, c) + box(-165, 0, 0, 45, 110, 140, c) + box(165, 0, 0, 45, 110, 140, c)


def m_drop(c):
    return ball(0, 0, 0, 46, c or "blue") + cyl(0, 48, 0, 38, 46, c or "blue", 2)


def m_ice(c):
    return box(0, 0, 0, 120, 120, 120, c or "ice")


def m_water(c):
    return box(0, 0, 0, 620, 220, 200, c or "blue")


def m_pinch(c):
    return box(0, 0, 0, 60, 60, 60, c or "white")


def m_line(c):
    return box(0, 0, 0, 640, 8, 8, c or "navy")


MODELS = {n[2:]: f for n, f in list(globals().items()) if n.startswith("m_")}
EFFECTS = {"flow", "arrow", "label", "wave", "ring", "rainbow", "cross"}


# ---------------------------------------------------------------
# الكاميرا والرسم
# ---------------------------------------------------------------
class Camera:
    def __init__(self, t, p):
        self.yaw = 0.32 * math.sin(t * 1.3)
        self.pitch = 0.24
        self.zoom = 1.12 - 0.12 * ease(p * 7) + 0.07 * p

    def __call__(self, pt):
        x, y, z = pt
        x, z = x * math.cos(self.yaw) + z * math.sin(self.yaw), -x * math.sin(self.yaw) + z * math.cos(self.yaw)
        y, z = y * math.cos(self.pitch) - z * math.sin(self.pitch), y * math.sin(self.pitch) + z * math.cos(self.pitch)
        k = 1800 / (1800 - z) * self.zoom
        return (W / 2 + x * k, H / 2 - y * k), z, k


def _place(prims, o, t, p):
    s = o.get("s", 1.0)
    x, y, z = o.get("at", (0, 0, 0))
    if "to" in o:
        u = ease(p * o.get("speed", 1.4))
        x, y = x + (o["to"][0] - x) * u, y + (o["to"][1] - y) * u
    y += o.get("bob", 0) * math.sin(t * 6)
    x += o.get("shake", 0) * math.sin(t * 38)
    if "grow" in o:
        s *= o["grow"][0] + (o["grow"][1] - o["grow"][0]) * ease(p * 1.5)
    spin, roll = o.get("spin", 0) * t, o.get("roll", 0) * t

    def move(q):
        a, b, c = q
        if roll:
            a, b = a * math.cos(roll) - b * math.sin(roll), a * math.sin(roll) + b * math.cos(roll)
        if spin:
            a, c = a * math.cos(spin) + c * math.sin(spin), -a * math.sin(spin) + c * math.cos(spin)
        return (a * s + x, b * s + y, c * s + z)

    for kind, data, color in prims:
        if kind == "ball":
            yield kind, [move(data[0]), data[1] * s], color
        else:
            yield kind, [move(q) for q in data], color


def _scaled(pts):
    return [(x * S, y * S) for x, y in pts]


def _draw_solids(d, cam, prims):
    ordered = []
    for kind, data, color in prims:
        if kind == "ball":
            xy, z, k = cam(data[0])
            ordered.append((z + data[1] * 0.5, kind, xy, data[1] * k, color))
        else:
            seen = [cam(q) for q in data]
            a, b, c = data[0], data[1], data[2]
            u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            size = math.sqrt(sum(i * i for i in n)) or 1
            light = abs(n[0] * -0.35 + n[1] * 0.75 + n[2] * 0.56) / size
            ordered.append((sum(q[1] for q in seen) / len(seen), kind, [q[0] for q in seen], None,
                            shade(color, 0.66 + 0.45 * light)))
    for _, kind, xy, r, color in sorted(ordered, key=lambda i: i[0]):
        if kind == "face":
            d.polygon(_scaled(xy), fill=color, outline=shade(color, 0.86))
            continue
        for i in range(6):
            u = i / 5
            rr = r * (1 - 0.8 * u)
            cx, cy = xy[0] - r * 0.34 * u, xy[1] - r * 0.34 * u
            d.ellipse([(cx - rr) * S, (cy - rr) * S, (cx + rr) * S, (cy + rr) * S], fill=shade(color, 0.72 + 0.66 * u))


def _arrow(d, a, b, color, width):
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    if math.dist(a, b) < 4:
        return
    head = width * 2.6
    base = (b[0] - head * math.cos(ang), b[1] - head * math.sin(ang))
    d.line(_scaled([a, base]), fill=color, width=int(width * S))
    n = head * 0.7
    d.polygon(_scaled([b, (base[0] - n * math.sin(ang), base[1] + n * math.cos(ang)),
                       (base[0] + n * math.sin(ang), base[1] - n * math.cos(ang))]), fill=color)


def render_scene(beat, t, p, local=None):
    cam = Camera(t, p)
    # نفس تدرّج الإطار الكامل حتى لا يظهر حدّ بين الرسم والخلفية
    img = background(W, 1920).crop((0, 300, W, 300 + H)).resize((W * S, H * S))
    d = ImageDraw.Draw(img)
    cx, cy = W / 2, H / 2
    for i in range(14):  # جسيمات خلفية سريعة تعطي إحساسًا بالحركة
        x = (i * 263 + t * (60 + i * 9)) % (W + 80) - 40
        y = (i * 171 + 30 * math.sin(t * 2 + i)) % H
        r = 6 + i % 4 * 4
        d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=(255, 255, 255))
    floor = [cam((x, -330, z))[0] for x, z in ((-430, -260), (430, -260), (430, 260), (-430, 260))]
    d.polygon(_scaled(floor), fill=(190, 222, 245))
    solids, flat = [], []
    for name, o in beat["view"]:
        if name in EFFECTS:
            flat.append((name, o))
        else:
            solids.extend(_place(MODELS[name](o.get("c")), o, t, p))
    for name, o in flat:  # قوس المطر خلف المجسمات
        if name == "rainbow":
            for i, col in enumerate((RED, ORANGE, YELLOW, GREEN, BLUE, (110, 90, 220))):
                r = 430 - i * 30
                d.arc([(cx - r) * S, (cy + 120 - r) * S, (cx + r) * S, (cy + 120 + r) * S], 180,
                      180 + 180 * ease(p * 1.6), fill=col, width=30 * S)
    _draw_solids(d, cam, solids)
    for name, o in flat:
        color = COLORS[o.get("c", "navy")]
        if name == "flow":
            a, b, n = o["a"], o["b"], o.get("n", 6)
            balls = []
            for i in range(n):
                u = (t * o.get("speed", 0.9) + i / n) % 1
                jitter = 22 * math.sin(i * 2.4 + t * 5)
                q = (a[0] + (b[0] - a[0]) * u + jitter, a[1] + (b[1] - a[1]) * u, 110)
                balls += ball(*q, o.get("r", 16), color)
            _draw_solids(d, cam, balls)
        elif name == "arrow":
            a, b = cam((*o["a"], 130))[0], cam((*o["b"], 130))[0]
            u = ease(p * 2.5)
            end = (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)
            pulse = 1 + 0.12 * math.sin(t * 9)
            _arrow(d, a, end, WHITE, 30 * pulse)
            _arrow(d, a, end, color, 20 * pulse)
        elif name in ("wave", "ring"):
            x, y = cam((*o["a"], 130))[0]
            for i in range(3):
                r = 25 + ((t * 1.3 + i / 3) % 1) * o.get("r", 150)
                if name == "ring":
                    d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], outline=color, width=9 * S)
                else:
                    a0 = o.get("dir", 0)
                    d.arc([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], a0 - 50, a0 + 50, fill=color, width=13 * S)
        elif name == "cross":
            x, y = cam((*o["a"], 160))[0]
            r = 55 * ease(p * 3) * (1 + 0.1 * math.sin(t * 8))
            for sign in (1, -1):
                d.line(_scaled([(x - r, y - r * sign), (x + r, y + r * sign)]), fill=RED, width=24 * S)
    for name, o in flat:
        if name == "label" and p >= o.get("after", 0):
            x, y = cam((*o["a"], 150))[0]
            f = font(o.get("size", 56) * S)
            x = min(max(x, f.getlength(o["text"], direction="rtl") / S / 2 + 50),
                    W - f.getlength(o["text"], direction="rtl") / S / 2 - 50)
            kw = dict(font=f, anchor="mm", direction="rtl", language="ar")
            l, tp, r, bt = d.textbbox((x * S, y * S), o["text"], **kw)
            d.rounded_rectangle([l - 44, tp - 26, r + 44, bt + 26], radius=44, fill=COLORS[o.get("c", "navy")])
            d.text((x * S, y * S), o["text"], fill=NAVY if o.get("c") in ("yellow", "white", "cream", "ice") else WHITE, **kw)
    return img.reduce(S)
