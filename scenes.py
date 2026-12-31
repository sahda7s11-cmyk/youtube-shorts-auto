"""رسوم توضيحية متحركة لكل جملة في episodes.json.

كل دالة مشهد تستقبل (c, t, p): لوحة الرسم، والزمن بالثواني، ونسبة التقدم 0..1.
اللوحة 1080×1100 وترسم بضعف الدقة ثم تصغر لتنعيم الحواف.
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, S = 1080, 1100, 2
FONT_PATH = str(Path(__file__).parent / "NotoSansArabic.ttf")

BG = (14, 22, 38)
GRID = (24, 36, 58)
WHITE = (240, 244, 250)
GREY = (125, 140, 165)
DARK = (58, 72, 100)
BLUE = (70, 150, 255)
WATER = (32, 92, 160)
YELLOW = (255, 208, 60)
RED = (255, 98, 90)
GREEN = (80, 214, 150)
ORANGE = (255, 150, 60)
STONE = (188, 164, 128)

_fonts = {}


def font(size, weight="Bold"):
    key = (size, weight)
    if key not in _fonts:
        f = ImageFont.truetype(FONT_PATH, size, layout_engine=ImageFont.Layout.RAQM)
        f.set_variation_by_name(weight)
        _fonts[key] = f
    return _fonts[key]


class Canvas:
    def __init__(self):
        self.img = Image.new("RGB", (W * S, H * S), BG)
        self.d = ImageDraw.Draw(self.img)
        for x in range(0, W + 1, 90):
            self.line([(x, 0), (x, H)], GRID, 2)
        for y in range(0, H + 1, 90):
            self.line([(0, y), (W, y)], GRID, 2)

    def _p(self, pts):
        return [(x * S, y * S) for x, y in pts]

    def line(self, pts, color=WHITE, width=6):
        self.d.line(self._p(pts), fill=color, width=int(width * S), joint="curve")

    def poly(self, pts, fill=None, outline=None, width=4):
        if fill:
            self.d.polygon(self._p(pts), fill=fill)
        if outline:
            self.line(list(pts) + [pts[0]], outline, width)

    def rect(self, x0, y0, x1, y1, fill=None, outline=None, width=4, r=0):
        self.d.rounded_rectangle(
            [x0 * S, y0 * S, x1 * S, y1 * S], radius=r * S, fill=fill,
            outline=outline, width=int(width * S) if outline else 0)

    def circle(self, x, y, r, fill=None, outline=None, width=4):
        self.d.ellipse(
            [(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=fill,
            outline=outline, width=int(width * S) if outline else 0)

    def arrow(self, x0, y0, x1, y1, color=YELLOW, width=14, head=34):
        a = math.atan2(y1 - y0, x1 - x0)
        if math.hypot(x1 - x0, y1 - y0) < 2:
            return
        bx, by = x1 - head * math.cos(a), y1 - head * math.sin(a)
        self.line([(x0, y0), (bx, by)], color, width)
        n = head * 0.7
        self.poly([(x1, y1), (bx - n * math.sin(a), by + n * math.cos(a)),
                   (bx + n * math.sin(a), by - n * math.cos(a))], fill=color)

    def label(self, x, y, text, color=WHITE, size=46):
        self.d.text((x * S, y * S), text, font=font(size * S), fill=color,
                    anchor="mm", direction="rtl", language="ar")

    def finish(self):
        return self.img.reduce(S)


def ease(v):
    v = max(0.0, min(1.0, v))
    return v * v * (3 - 2 * v)


def wave(t, speed=1.0):
    return math.sin(t * speed * 2 * math.pi)


def flow(c, x0, y0, x1, y1, t, color=YELLOW, n=4, r=11, speed=0.6):
    for i in range(n):
        u = (t * speed + i / n) % 1
        c.circle(x0 + (x1 - x0) * u, y0 + (y1 - y0) * u, r, fill=color)


# ---------------- المصعد ----------------
def _lift(c, t, car_y, hi=None):
    cw_y = 1000 - car_y
    for x in (190, 600, 625, 815):
        c.line([(x, 150), (x, 1060)], DARK, 8)
    c.circle(600, 110, 120, outline=GREY, width=18)
    for k in range(6):
        a = k * math.pi / 3 + car_y / 120
        c.line([(600, 110), (600 + 105 * math.cos(a), 110 + 105 * math.sin(a))], GREY, 8)
    rope = YELLOW if hi == "rope" else WHITE
    c.line([(480, 110), (480, car_y)], rope, 7)
    c.line([(720, 110), (720, cw_y)], rope, 7)
    c.rect(260, car_y, 560, car_y + 300, fill=BLUE, r=16)
    c.rect(300, car_y + 50, 405, car_y + 260, fill=BG, r=6)
    c.rect(415, car_y + 50, 520, car_y + 260, fill=BG, r=6)
    c.rect(635, cw_y, 805, cw_y + 250, fill=ORANGE if hi == "cw" else GREY, r=10)
    for i in range(1, 5):
        c.line([(635, cw_y + i * 50), (805, cw_y + i * 50)], BG, 5)
    return cw_y


def lift_hook(c, t, p):
    y = 640 - 320 * ease(p) + 8 * wave(t, 1.3)
    _lift(c, t, y)
    c.arrow(130, y + 270, 130, y + 20, GREEN)


def lift_parts(c, t, p):
    y = 480 + 90 * wave(t, 0.25)
    hi = "cw" if p < 0.55 else "rope"
    cw = _lift(c, t, y, hi)
    c.label(720, cw + 300, "الثقل الموازن", ORANGE)
    c.label(320, 240, "حبال فولاذية", YELLOW if hi == "rope" else WHITE)
    c.label(890, 110, "بكرة", WHITE)


def lift_mass(c, t, p):
    base = 900
    c.line([(80, base), (1000, base)], WHITE, 8)
    car = 360 * ease(p * 2.2)
    c.rect(620, base - car, 860, base, fill=BLUE, r=8)
    c.label(740, base + 60, "المقصورة")
    c.rect(220, base - car, 460, base, fill=GREY, r=8)
    extra = 170 * ease((p - 0.45) * 3)
    if extra > 4:
        c.rect(220, base - car - extra, 460, base - car, fill=ORANGE, r=8)
        c.label(340, base - car - extra - 55, "من ٤٠ إلى ٥٠٪ من الحمولة", ORANGE, 40)
    c.label(340, base + 60, "الثقل الموازن")
    flow(c, 500, base - car, 580, base - car, t, WHITE, 3, 8, 1.2)


def lift_opposite(c, t, p):
    y = 690 - 430 * ease((p * 1.6) % 1 if p < 0.62 else 1) + 12 * wave(t, 0.9)
    cw = _lift(c, t, y)
    c.arrow(130, y + 260, 130, y + 20, GREEN)
    c.arrow(900, cw + 20, 900, cw + 260, ORANGE)
    c.label(130, y - 40, "صعود", GREEN)
    c.label(900, cw - 40, "نزول", ORANGE)


def lift_motor(c, t, p):
    c.circle(540, 430, 190, fill=DARK, outline=GREY, width=16)
    for k in range(8):
        a = k * math.pi / 4 + t * 1.8
        c.line([(540, 430), (540 + 160 * math.cos(a), 430 + 160 * math.sin(a))], GREY, 14)
    c.circle(540, 430, 55, fill=YELLOW)
    c.label(540, 150, "المحرك")
    c.line([(350, 430), (350, 720)], WHITE, 8)
    c.line([(730, 430), (730, 720)], WHITE, 8)
    c.rect(250, 720, 450, 900, fill=BLUE, r=12)
    c.rect(630, 720, 830, 860, fill=GREY, r=12)
    c.label(350, 960, "المقصورة")
    c.label(730, 960, "الثقل")
    g = 30 + 90 * ease(p * 2) + 10 * wave(t, 1.5)
    c.arrow(130, 720, 130, 720 + g, RED, 20)
    c.label(160, 640, "الفرق", RED)


# ---------------- السفينة ----------------
def _sea(c, t, level=600):
    pts = [(x, level + 14 * math.sin(x / 90 + t * 3)) for x in range(0, W + 30, 30)]
    c.poly(pts + [(W, H), (0, H)], fill=WATER)
    c.line(pts, BLUE, 8)


def _hull(c, x, y, k=1.0, air=False):
    pts = [(x - 340 * k, y), (x + 340 * k, y), (x + 240 * k, y + 190 * k), (x - 240 * k, y + 190 * k)]
    c.poly(pts, fill=DARK if air else GREY, outline=WHITE, width=8)


def ship_hook(c, t, p):
    _sea(c, t)
    _hull(c, 700, 520 + 14 * wave(t, 0.6), 0.75)
    c.rect(680, 390, 790, 520 + 14 * wave(t, 0.6), fill=ORANGE)
    y = 300 + 600 * ease(p * 1.5)
    c.rect(130, y, 290, y + 140, fill=GREY, outline=WHITE, r=6)
    c.label(210, y - 50, "حديد")
    for i in range(5):
        c.circle(150 + i * 32, y - 100 - (t * 120 + i * 37) % 120, 9, outline=WHITE, width=3)


def ship_force(c, t, p):
    _sea(c, t, 420)
    y = 430 + 150 * ease(p * 1.7)
    c.rect(400, y, 680, y + 250, fill=ORANGE, r=14)
    c.label(540, y + 125, "جسم", BG, 56)
    g = 190 * ease(p * 2) + 14 * wave(t, 1.4)
    for x in (450, 540, 630):
        c.arrow(x, y + 260 + g, x, y + 265, GREEN, 18)
    c.label(240, y + 340, "دفع الماء", GREEN)
    for sx, d in ((380, -1), (700, 1)):
        c.arrow(sx, 470, sx + d * (60 + 150 * ease(p)), 370 - 20 * wave(t), BLUE, 14)
    c.label(870, 290, "الماء المزاح", BLUE)


def ship_block(c, t, p):
    _sea(c, t, 300)
    y = 330 + 420 * ease(p * 1.2)
    c.rect(430, y, 650, y + 200, fill=GREY, outline=WHITE, r=6)
    c.arrow(470, y + 100, 470, y + 100 + 220, RED, 22)
    c.arrow(610, y + 100, 610, y + 100 - 120 - 8 * wave(t, 2), GREEN, 22)
    c.label(310, y + 260, "الوزن", RED)
    c.label(770, y + 30, "الدفع", GREEN)
    flow(c, 200, 1050, 200, 350, t, BLUE, 6, 8, 0.4)


def ship_hull(c, t, p):
    _sea(c, t, 520)
    y = 260 + 260 * ease(p * 1.4) + 8 * wave(t, 0.8)
    _hull(c, 540, y, 1.25, air=True)
    for i in range(12):
        x = 320 + (i % 6) * 88 + 14 * math.sin(t * 2 + i)
        c.circle(x, y + 60 + (i // 6) * 90 + 10 * math.cos(t * 3 + i), 16, outline=WHITE, width=4)
    c.label(540, y - 60, "هواء", WHITE, 56)
    for d in (-1, 1):
        c.arrow(540 + d * 330, 640, 540 + d * (380 + 110 * ease(p)), 450, BLUE, 16)
    c.label(540, 960, "ماء مزاح كثير", BLUE)


def ship_balance(c, t, p):
    _sea(c, t, 560)
    y = 450 + 40 * wave(t, 0.7) * (1 - ease(p * 1.2))
    _hull(c, 540, y, 1.0, air=True)
    n = 150 + 110 * ease(p * 1.6)
    c.arrow(430, y + 60, 430, y + 60 + 260, RED, 22)
    c.arrow(650, y + 100 + n, 650, y + 100, GREEN, 22)
    c.label(200, y + 290, "وزن السفينة", RED)
    c.label(890, y + 290, "دفع الماء", GREEN)
    if p > 0.6:
        c.label(540, 180, "متساويان", YELLOW, 72)
    flow(c, 120, 800, 960, 800, t, BLUE, 7, 7, 0.25)


# ---------------- القوس ----------------
CX, CY, R0, R1, N = 540, 760, 260, 400, 11


def _block(i, shift=(0, 0)):
    a0, a1 = math.pi + i * math.pi / N, math.pi + (i + 1) * math.pi / N
    pts = [(CX + r * math.cos(a) + shift[0], CY + r * math.sin(a) + shift[1])
           for r, a in ((R0, a0), (R1, a0), (R1, a1), (R0, a1))]
    return pts


def _arch(c, fill=STONE, piers=True):
    for i in range(N):
        c.poly(_block(i), fill=fill, outline=BG, width=6)
    if piers:
        for x in (CX - R1, CX + R0):
            c.rect(x, CY, x + R1 - R0, 1040, fill=STONE, outline=BG, width=6)
    c.line([(40, 1040), (1040, 1040)], WHITE, 8)


def arch_hook(c, t, p):
    _arch(c)
    for i in range(3):
        y = 680 + ((t * 0.7 + i / 3) % 1) * 250
        c.arrow(470 + i * 70, y, 470 + i * 70, y + 80, GREY, 8, 24)
    pulse = 70 + 14 * wave(t, 1.2)
    c.label(540, 180, "؟", YELLOW, int(150 + pulse / 3))


def arch_build(c, t, p):
    c.line([(40, 1040), (1040, 1040)], WHITE, 8)
    for x in (CX - R1, CX + R0):
        c.rect(x, CY, x + R1 - R0, 1040, fill=STONE, outline=BG, width=6)
    drop = 280 * ease((p - 0.72) / 0.25)
    pts = [(CX + (R0 - 6) * math.cos(math.pi + k * math.pi / 30),
            CY + (R0 - 6) * math.sin(math.pi + k * math.pi / 30) + drop) for k in range(31)]
    c.poly(pts, fill=ORANGE)
    c.label(540, 700 + drop * 0.7, "قالب مؤقت", BG, 44)
    order = [0, 10, 1, 9, 2, 8, 3, 7, 4, 6, 5]
    for n, i in enumerate(order):
        u = ease((p - n * 0.055) / 0.09)
        if u > 0:
            c.poly(_block(i, (0, -260 * (1 - u))), fill=YELLOW if i == 5 else STONE, outline=BG, width=6)
    flow(c, 80, 1070, 1000, 1070, t, GREY, 5, 7, 0.3)
    if p > 0.6:
        c.label(540, 200, "حجر القمة", YELLOW)


def arch_forces(c, t, p):
    _arch(c)
    path = [(CX - 330, 1030), (CX - 330, CY)]
    path += [(CX + 330 * math.cos(math.pi + k * math.pi / 40), CY + 330 * math.sin(math.pi + k * math.pi / 40))
             for k in range(1, 40)]
    path += [(CX + 330, CY), (CX + 330, 1030)]
    c.line(path, RED, 8)
    half = len(path) // 2
    for side in (path[half::-1], path[half:]):
        for j in range(4):
            u = (t * 0.45 + j / 4) % 1
            x, y = side[int(u * (len(side) - 1))]
            c.circle(x, y, 20, fill=YELLOW)
    top = 150 + 30 * wave(t, 1.0)
    c.arrow(540, top, 540, 350, YELLOW, 22)
    c.label(700, 190, "الحمل", YELLOW)


def arch_stress(c, t, p):
    if p < 0.62:
        gap = 70 * ease(p * 2.5) + 10 * wave(t, 1.5)
        c.label(540, 180, "الضغط: يتحمله جيدًا", GREEN, 56)
        c.rect(390, 400, 690, 700, fill=STONE, r=8)
        c.arrow(120 + gap, 550, 385, 550, GREEN, 26, 50)
        c.arrow(960 - gap, 550, 695, 550, GREEN, 26, 50)
    else:
        q = ease((p - 0.62) * 4)
        d = 90 * q
        c.label(540, 180, "الشد: يشقه", RED, 56)
        zig = [(540, 400), (570, 480), (520, 560), (565, 640), (540, 700)]
        c.poly([(390 - d, 400)] + [(x - d, y) for x, y in zig] + [(390 - d, 700)], fill=STONE)
        c.poly([(690 + d, 400)] + [(x + d, y) for x, y in zig] + [(690 + d, 700)], fill=STONE)
        e = 12 * wave(t, 2)
        c.arrow(300 - d, 550, 100 - e, 550, RED, 26, 50)
        c.arrow(780 + d, 550, 980 + e, 550, RED, 26, 50)
    flow(c, 200, 900, 880, 900, t, GREY, 6, 9, 0.4)


def arch_thrust(c, t, p):
    _arch(c)
    g = 90 * ease(p * 2.5) + 12 * wave(t, 1.3)
    c.arrow(230, 800, 140 - g * 0.5, 800, RED, 22)
    c.arrow(850, 800, 940 + g * 0.5, 800, RED, 22)
    u = ease((p - 0.4) * 3)
    if u > 0:
        for d in (-1, 1):
            x = 540 + d * (400 + 130 * (1 - u))
            c.poly([(x, 760), (x + d * 120, 1040), (x, 1040)], fill=GREEN)
        c.label(540, 940, "دعامتان", GREEN, 56)
    c.label(540, 200, "دفع إلى الخارج", RED)


# ---------------- العارضة ----------------
def _section(c, cx, cy, k=1.0, fl=YELLOW, web=GREY):
    c.rect(cx - 200 * k, cy - 280 * k, cx + 200 * k, cy - 200 * k, fill=fl, r=6)
    c.rect(cx - 200 * k, cy + 200 * k, cx + 200 * k, cy + 280 * k, fill=fl, r=6)
    c.rect(cx - 34 * k, cy - 200 * k, cx + 34 * k, cy + 200 * k, fill=web)


def beam_hook(c, t, p):
    k = 0.75 + 0.3 * ease(p)
    _section(c, 540, 550, k, GREY, GREY)
    for d in (-1, 1):
        off = 150 + 260 * ease(p * 1.4)
        x = 540 + d * off
        c.rect(x - 70, 550 - 190 * k, x + 70, 550 + 190 * k, outline=RED, width=7, r=8)
        c.arrow(x, 550, x + d * (80 + 20 * wave(t, 1.5)), 550, RED)
    c.label(540, 1000, "مقطع العارضة")


def _bent(c, sag, top=GREY, mid=None, bottom=GREY):
    xs = [120 + i * 35 for i in range(25)]
    f = lambda x: sag * math.sin(math.pi * (x - 120) / 840)
    up = [(x, 440 + f(x)) for x in xs]
    low = [(x, 640 + f(x)) for x in xs]
    c.poly(up + low[::-1], fill=DARK)
    c.line(up, top, 26)
    c.line(low, bottom, 26)
    if mid:
        c.line([(x, 540 + f(x)) for x in xs], mid, 12)
    for x in (130, 950):
        c.poly([(x, 660), (x - 70, 790), (x + 70, 790)], fill=WHITE)
    return f


def beam_bend(c, t, p):
    sag = 110 * ease(p * 1.8) + 8 * wave(t, 1.1)
    _bent(c, sag, RED, None, BLUE)
    c.arrow(540, 190, 540, 420 + sag, YELLOW, 24)
    c.label(700, 230, "وزن", YELLOW)
    g = 30 * wave(t, 0.8)
    c.arrow(250 + g, 350, 450, 390, RED)
    c.arrow(830 - g, 350, 630, 390, RED)
    c.label(220, 290, "انضغاط", RED)
    c.arrow(450, 870, 230 - g, 850, BLUE)
    c.arrow(630, 870, 850 + g, 850, BLUE)
    c.label(540, 950, "تمدد", BLUE)


def beam_neutral(c, t, p):
    sag = 70 + 45 * wave(t, 0.45)
    f = _bent(c, sag, RED, GREEN, BLUE)
    for j in range(5):
        x = 140 + ((t * 0.3 + j / 5) % 1) * 800
        c.circle(x, 540 + f(x), 18, fill=WHITE)
    c.arrow(540, 270, 540, 525 + sag, GREEN, 8)
    c.label(540, 220, "المحور المتعادل", GREEN, 56)


def beam_flanges(c, t, p):
    _section(c, 380, 550)
    c.line([(90, 550), (670, 550)], GREEN, 6)
    g = ease(p * 1.8)
    for i in range(-5, 6):
        length = i * 46 * g * (1 + 0.08 * wave(t, 1.2))
        y = 550 + i * 52
        if i:
            c.arrow(820, y, 820 - length * (1 if i else 0), y, RED if i < 0 else BLUE, 10, 24)
    c.line([(820, 250), (820, 850)], WHITE, 5)
    c.label(840, 180, "الإجهاد")
    c.label(380, 190, "شفة علوية", YELLOW)
    c.label(380, 920, "شفة سفلية", YELLOW)


def beam_web(c, t, p):
    s = 90 * ease(p * 2) * (0.75 + 0.25 * wave(t, 0.8))
    for i, col in enumerate((RED, ORANGE, YELLOW)):
        dx = (i - 1) * s
        c.rect(230 + dx, 300 + i * 90, 850 + dx, 380 + i * 90, fill=col, r=8)
    c.arrow(330, 230, 720 + s, 230, RED)
    c.arrow(750, 610, 360 - s, 610, YELLOW)
    c.label(540, 130, "القص", WHITE, 62)
    _section(c, 540, 850, 0.6, GREY, GREEN)


def beam_compare(c, t, p):
    for cx, name, solid in ((790, "مصمتة", True), (290, "على شكل العارضة", False)):
        if solid:
            c.rect(cx - 150, 260, cx + 150, 596, fill=GREY, r=8)
        else:
            _section(c, cx, 428, 0.6)
        c.label(cx, 690, name)
        h = (260 if solid else 140) * ease(p * 1.8)
        c.rect(cx - 90, 1000 - h, cx + 90, 1000, fill=RED if solid else GREEN, r=8)
        flow(c, cx - 70, 1030, cx + 70, 1030, t, WHITE, 3, 7, 0.8)
    c.label(540, 880, "المادة", WHITE)
    c.label(540, 140, "عالية المقاومة بمادة أقل", YELLOW, 50)


# ---------------- الترمس ----------------
def _flask(c, t, cap=True, liquid=ORANGE, level=480):
    c.rect(300, 250, 780, 1010, fill=DARK, outline=WHITE, width=8, r=90)
    c.rect(360, 310, 720, 950, fill=BG, outline=GREY, width=8, r=60)
    c.rect(385, level, 695, 925, fill=liquid, r=40)
    pts = [(x, level + 9 * math.sin(x / 40 + t * 4)) for x in range(395, 686, 15)]
    c.line(pts, YELLOW, 8)
    if cap:
        c.rect(380, 180, 700, 300, fill=BLUE, r=22)


def _steam(c, t, x, y, color=WHITE):
    for i in range(3):
        u = (t * 0.5 + i / 3) % 1
        pts = [(x + i * 70 - 70 + 22 * math.sin(k / 2 + t * 4), y - u * 90 - k * 13) for k in range(9)]
        c.line(pts, color, 7)


def flask_hook(c, t, p):
    _flask(c, t, cap=False)
    _steam(c, t, 540, 260)
    c.arrow(160, 800, 160, 800 - 420 * ease(p * 1.5), ORANGE, 30, 60)
    c.label(160, 870, "ساخن", ORANGE, 56)


def flask_parts(c, t, p):
    _flask(c, t)
    u = ease(p * 2)
    c.arrow(1030, 420, 1030 - 310 * u, 420, GREY)
    c.label(930, 350, "وعاء داخلي", GREY, 40)
    c.arrow(60, 640, 60 + 270 * u, 640, YELLOW)
    c.label(150, 570, "فراغ", YELLOW, 56)
    for i in range(8):
        v = (t * 0.35 + i / 8) % 1
        c.circle(330 - 280 * v, 700 + 25 * math.sin(i * 2 + t * 3), 10, outline=WHITE, width=3)


def flask_conduction(c, t, p):
    c.label(540, 140, "التوصيل", WHITE, 60)
    for row in range(5):
        for col in range(4):
            amp = 14 * max(0, 1 - col * 0.15)
            x = 110 + col * 80 + amp * math.sin(t * 14 + row + col * 2)
            c.circle(x, 340 + row * 110, 30, fill=ORANGE)
            c.circle(760 + col * 80 + 2 * math.sin(t * 5 + row), 340 + row * 110, 30, fill=GREY)
    c.rect(430, 270, 710, 850, outline=YELLOW, width=7, r=20)
    c.label(570, 920, "فراغ", YELLOW, 56)
    u = (t * 0.8) % 1
    x = 380 + 45 * math.sin(math.pi * u)
    c.arrow(360, 560, x + 30, 560, RED, 18)
    c.circle(570, 560, 60 + 5 * wave(t, 2), outline=RED, width=10)
    c.line([(535, 525), (605, 595)], RED, 12)
    c.line([(605, 525), (535, 595)], RED, 12)


def flask_radiation(c, t, p):
    c.rect(150, 280, 210, 900, fill=WHITE)
    c.rect(870, 280, 930, 900, fill=WHITE)
    c.rect(330, 420, 750, 900, fill=ORANGE, r=40)
    c.label(540, 660, "شراب ساخن", BG, 56)
    for k, y in enumerate((470, 610, 750)):
        u = (t * 0.7 + k / 3) % 1
        for d, wall in ((-1, 220), (1, 860)):
            start = 540 + d * 210
            x = start + (wall - start) * (u * 2 if u < 0.5 else 2 - u * 2)
            col = RED if u < 0.5 else YELLOW
            c.line([(x - 45 + i * 9, y + 16 * math.sin(i * 1.4)) for i in range(11)], col, 8)
    c.label(540, 180, "سطح لامع يعكس الإشعاع", YELLOW, 52)


def flask_cap(c, t, p):
    y = -170 + 170 * ease(p * 2)
    _flask(c, t, cap=False, level=560)
    c.rect(380, 180 + y, 700, 300 + y, fill=BLUE, r=22)
    for i in range(7):
        u = (t * 0.6 + i / 7) % 1
        x = 430 + i * 37
        top = 320 + 200 * abs(1 - 2 * u)
        c.circle(x, top, 13, fill=WHITE)
    c.label(910, 240, "غطاء محكم", BLUE, 48)


def flask_leak(c, t, p):
    _flask(c, t)
    for i, (x0, y0, x1, y1) in enumerate(((540, 180, 540, 30), (300, 400, 130, 360), (780, 700, 960, 740))):
        flow(c, x0, y0, x1, y1, t + i * 0.3, RED, 3, 11, 0.35)
    h = 560 - 190 * ease(p)
    c.rect(930, 260, 990, 850, outline=WHITE, width=6, r=30)
    c.rect(942, 838 - h, 978, 838, fill=RED, r=16)
    c.label(930, 930, "تبريد بطيء", WHITE, 42)


# ---------------- البكرة ----------------
def _pulley(c, t, y, tension=False, hand_y=None):
    c.rect(150, 80, 930, 130, fill=GREY)
    hy = hand_y if hand_y is not None else 1720 - 2 * y
    c.line([(390, 130), (390, y)], WHITE, 10)
    pts = [(510 - 120 * math.cos(math.pi * k / 20), y + 120 * math.sin(math.pi * k / 20)) for k in range(21)]
    c.line(pts, WHITE, 10)
    c.line([(630, y), (630, 260), (790, 260), (790, hy)], WHITE, 10)
    c.line([(710, 130), (710, 180)], GREY, 14)
    c.circle(710, 260, 80, outline=GREY, width=18)
    c.circle(510, y, 112, outline=BLUE, width=22)
    a = y / 45
    for k in range(3):
        b = a + k * math.pi / 3
        dx, dy = 100 * math.cos(b), 100 * math.sin(b)
        c.line([(510 - dx, y - dy), (510 + dx, y + dy)], BLUE, 9)
    c.line([(510, y), (510, y + 180)], GREY, 16)
    c.rect(400, y + 180, 620, y + 350, fill=ORANGE, r=14)
    c.label(510, y + 265, "الحمل", BG, 50)
    c.circle(790, hy, 34, fill=YELLOW)
    if tension:
        for x in (390, 630):
            c.arrow(x, y - 30, x, y - 200 - 10 * wave(t, 1.5), GREEN, 18)
    return hy


def pulley_hook(c, t, p):
    y = 640 - 230 * ease(p) + 6 * wave(t, 1.5)
    hy = _pulley(c, t, y)
    c.arrow(880, hy - 40, 880, hy + 150, YELLOW, 22)
    c.label(930, hy + 220, "نصف القوة", YELLOW, 44)


def pulley_moving(c, t, p):
    y = 560 + 150 * wave(t, 0.3)
    _pulley(c, t, y)
    c.circle(510, y, 150 + 9 * wave(t, 1.4), outline=YELLOW, width=8)
    c.arrow(200, y + 120, 200, y - 140, GREEN)
    c.arrow(200, y - 100, 200, y + 160, GREEN)
    c.label(200, y + 240, "تتحرك", GREEN)


def pulley_split(c, t, p):
    y = 600 + 20 * wave(t, 0.7)
    _pulley(c, t, y, tension=p > 0.2)
    if p > 0.35:
        c.label(260, y - 180, "نصف", GREEN, 60)
        c.label(520, y - 180, "نصف", GREEN, 60)
    flow(c, 390, 130, 390, y, t, YELLOW, 4, 8, 0.5)


def pulley_distance(c, t, p):
    u = ease(p * 1.25)
    y = 640 - 200 * u
    hy = 420 + 400 * u
    _pulley(c, t, y, hand_y=hy)
    c.arrow(180, 820, 180, 820 - 200 * u, GREEN, 18)
    c.arrow(890, 420, 890, 420 + 400 * u, YELLOW, 18)
    c.label(180, 880, "متر واحد", GREEN)
    c.label(930, 890, "متران", YELLOW)
    flow(c, 790, 280, 790, hy, t, RED, 5, 9, 0.6)


def pulley_work(c, t, p):
    u = ease(p * 1.6)
    for x, y0, w, h, name, col in ((140, 300, 320, 200, "دون بكرة متحركة", RED),
                                   (600, 300, 160, 400, "مع البكرة المتحركة", GREEN)):
        c.rect(x, y0, x + w, y0 + h * u + 6, fill=col, r=8)
        c.label(x + w / 2, 220, name, col, 38)
    c.label(300, 800, "قوة كبيرة، مسافة قصيرة", WHITE, 34)
    c.label(750, 800, "نصف القوة، ضعف المسافة", WHITE, 34)
    c.label(540, 920, "الشغل نفسه", YELLOW, 64)
    flow(c, 100, 1020, 980, 1020, t, ORANGE, 8, 10, 0.3)
    c.label(540, 1060, "والاحتكاك يضيف قليلًا", ORANGE, 30)


SCENES = {name: fn for name, fn in globals().items()
          if callable(fn) and name.split("_")[0] in ("lift", "ship", "arch", "beam", "flask", "pulley")
          and not name.startswith("_")}


def render_scene(name, t, p):
    canvas = Canvas()
    SCENES[name](canvas, t, p)
    return canvas.finish()
