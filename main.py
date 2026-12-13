#!/usr/bin/env python3
"""One Image: The Cat Is Innocent.

A cat sits primly with its eyes closed, the picture of innocence --
except for the long strand of melted cheese still connecting its mouth
to the open pizza box at its feet, where one slice is missing, and a
pepperoni stuck to its cheek.

Pure standard library. The scene is drawn with a small scanline
rasteriser at 2x supersampling, box-downsampled to 1024x1024 and
written as a PNG. Fully deterministic and offline.
"""

import math
import os
import struct
import zlib

SIZE = 1024          # final image is SIZE x SIZE
SS = 2               # supersampling factor while drawing
W = SIZE * SS
H = SIZE * SS


def rgb(hexstr):
    return (int(hexstr[1:3], 16), int(hexstr[3:5], 16), int(hexstr[5:7], 16))


# Palette -----------------------------------------------------------------
WALL = rgb("#f6e3bd")
WALL_DARK = rgb("#eed3a1")
FLOOR = rgb("#c98a56")
FLOOR_LINE = rgb("#b2763f")
BASEBOARD = rgb("#fff6e3")
RUG = rgb("#2e7f7a")
RUG_IN = rgb("#37948d")
RUG_RING = rgb("#f2c14e")
INK = rgb("#59331f")          # cartoon outline brown
CAT = rgb("#f39c3c")
CAT_DARK = rgb("#d97b26")
CAT_LIGHT = rgb("#ffb45e")
CREAM = rgb("#fff3dd")
PINK = rgb("#f29bb4")
PINK_DARK = rgb("#e56b8c")
BLUSH = rgb("#f7b26a")
BOX = rgb("#d9a05b")
BOX_IN = rgb("#e8bc7d")
BOX_DARK = rgb("#b97f3e")
CRUST = rgb("#e0a24f")
CHEESE = rgb("#ffc93c")
CHEESE_DARK = rgb("#f0a51f")
CHEESE_PALE = rgb("#ffd970")
PEPPERONI = rgb("#c93b2e")
PEPPERONI_DARK = rgb("#a52a20")
BASIL = rgb("#3e8e4f")
SHADOW = rgb("#a96f3d")


class Canvas:
    """Tiny RGB rasteriser; all coordinates are in final-image space."""

    def __init__(self):
        self.buf = bytearray(W * H * 3)

    def _set(self, x, y, color):
        if 0 <= x < W and 0 <= y < H:
            i = (y * W + x) * 3
            self.buf[i:i + 3] = bytes(color)

    def _span(self, x0, x1, y, color):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        i = (y * W + x0) * 3
        self.buf[i:i + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)

    def rect(self, x0, y0, x1, y1, color):
        for y in range(int(y0 * SS), int(y1 * SS)):
            self._span(int(x0 * SS), int(x1 * SS), y, color)

    def ellipse(self, cx, cy, rx, ry, color):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        y0, y1 = int(cy - ry), int(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._span(int(cx - dx), int(cx + dx), y, color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def polygon(self, points, color):
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(pts)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % n]
                if yy1 == yy2:
                    continue
                if min(yy1, yy2) <= y < max(yy1, yy2):
                    xs.append(x1 + (y - yy1) * (x2 - x1) / (yy2 - yy1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(int(xs[i]), int(xs[i + 1]), y, color)

    def thick_line(self, points, width, color):
        """Polyline with round joints/caps, stamped circles along segments."""
        r = width / 2.0
        for i in range(len(points) - 1):
            x1, y1 = points[i]
            x2, y2 = points[i + 1]
            dist = math.hypot(x2 - x1, y2 - y1)
            steps = max(1, int(dist * SS / 2))
            for s in range(steps + 1):
                t = s / steps
                self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color):
        steps = max(8, int(abs(a1 - a0) * max(rx, ry) * SS / 3))
        pts = []
        for s in range(steps + 1):
            a = a0 + (a1 - a0) * s / steps
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.thick_line(pts, width, color)

    def quad_bezier(self, p0, p1, p2, width0, width1, color):
        """Quadratic bezier stroke tapering from width0 to width1."""
        steps = 460
        prev = None
        for s in range(steps + 1):
            t = s / steps
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
            w = width0 + (width1 - width0) * t
            self.circle(x, y, w / 2.0, color)
            prev = (x, y)
        return prev

    # Outlined variants: draw a slightly larger INK shape first.
    def ellipse_o(self, cx, cy, rx, ry, color, ow=5):
        self.ellipse(cx, cy, rx + ow, ry + ow, INK)
        self.ellipse(cx, cy, rx, ry, color)

    def circle_o(self, cx, cy, r, color, ow=5):
        self.ellipse_o(cx, cy, r, r, color, ow)

    def polygon_o(self, points, color, ow=5):
        cx = sum(p[0] for p in points) / len(points)
        cy = sum(p[1] for p in points) / len(points)
        grown = []
        for x, y in points:
            dx, dy = x - cx, y - cy
            d = math.hypot(dx, dy) or 1.0
            grown.append((x + dx / d * ow, y + dy / d * ow))
        self.polygon(grown, INK)
        self.polygon(points, color)


def draw_scene(c):
    # --- room -------------------------------------------------------------
    c.rect(0, 0, SIZE, 712, WALL)
    c.rect(0, 712, SIZE, SIZE, FLOOR)
    for x in range(-200, SIZE + 200, 170):          # floor planks
        c.thick_line([(x, SIZE), (x + 90, 712)], 4, FLOOR_LINE)
    c.rect(0, 688, SIZE, 716, BASEBOARD)
    c.rect(0, 712, SIZE, 718, WALL_DARK)
    # a simple framed picture on the wall, hanging straight (for now)
    c.polygon_o([(96, 120), (300, 120), (300, 300), (96, 300)], rgb("#8a5a33"), 4)
    c.rect(116, 140, 280, 280, rgb("#bfe3ea"))
    c.circle(238, 190, 30, rgb("#ffd970"))
    c.polygon([(116, 280), (180, 205), (232, 280)], rgb("#5da463"))
    c.polygon([(190, 280), (252, 222), (280, 280)], rgb("#47854f"))

    # --- rug --------------------------------------------------------------
    c.ellipse(512, 892, 452, 112, RUG)
    c.ellipse(512, 892, 452, 112, RUG)
    c.ellipse(512, 892, 402, 92, RUG_RING)
    c.ellipse(512, 892, 382, 84, RUG_IN)
    c.ellipse(400, 902, 250, 46, SHADOW)            # cat shadow
    c.ellipse(778, 918, 225, 40, SHADOW)            # box shadow

    # --- pizza box (behind the cat's paw, right side) ---------------------
    # open lid leaning back, with a plain pizza emblem printed inside
    c.polygon_o([(596, 778), (962, 778), (1002, 548), (640, 548)], BOX_IN, 5)
    c.polygon([(640, 548), (1002, 548), (992, 600), (652, 600)], BOX_DARK)
    c.circle(806, 692, 64, BOX_DARK)
    c.circle(806, 692, 56, CREAM)
    c.circle(806, 692, 48, CHEESE)
    for (gx, gy) in [(788, 674), (826, 700), (796, 714)]:
        c.circle(gx, gy, 11, PEPPERONI)
    # box base
    c.polygon_o([(566, 778), (992, 778), (972, 946), (586, 946)], BOX, 5)
    c.polygon([(566, 778), (992, 778), (986, 824), (572, 824)], BOX_IN)
    # pizza, seen at a slant
    px, py, prx, pry = 779, 838, 198, 92
    c.ellipse_o(px, py, prx, pry, CRUST, 5)
    c.ellipse(px, py, prx - 22, pry - 16, CHEESE)
    for (gx, gy, gr) in [(700, 812, 34), (828, 800, 30), (884, 852, 32),
                         (760, 876, 30), (664, 862, 26), (838, 892, 24)]:
        c.ellipse(gx, gy, gr, gr * 0.52, CHEESE_PALE)
    # the missing wedge, pointing at the cat: bare greasy cardboard
    wedge = [(px, py)]
    for a_deg in range(156, 230, 4):
        a = math.radians(a_deg)
        wedge.append((px + (prx - 4) * math.cos(a), py + (pry - 4) * math.sin(a)))
    c.polygon(wedge, rgb("#cf9a58"))
    c.ellipse(px - 104, py + 16, 62, 26, rgb("#bd843f"))   # grease stain
    c.thick_line([wedge[1], (px, py), wedge[-1]], 8, CHEESE_DARK)
    for (gx, gy) in [(612, 826), (628, 862), (700, 852)]:   # cheese drips on cut
        c.circle(gx, gy, 9, CHEESE)
    # pepperoni + basil on what is left
    for (gx, gy) in [(724, 796), (856, 824), (788, 884), (908, 878), (690, 896)]:
        c.ellipse(gx, gy, 27, 15, PEPPERONI_DARK)
        c.ellipse(gx, gy - 2, 24, 13, PEPPERONI)
        c.circle(gx - 7, gy - 4, 4, PEPPERONI_DARK)
        c.circle(gx + 8, gy + 1, 3, PEPPERONI_DARK)
    for (gx, gy) in [(776, 812), (820, 862), (728, 852), (884, 806)]:
        c.ellipse(gx, gy, 13, 7, BASIL)

    # --- cat --------------------------------------------------------------
    cx = 392
    # haunches + body
    c.ellipse_o(cx - 168, 812, 104, 122, CAT, 5)
    c.ellipse_o(cx + 168, 812, 104, 122, CAT, 5)
    c.ellipse_o(cx, 652, 212, 268, CAT, 5)
    c.ellipse(cx, 712, 122, 186, CREAM)             # belly
    # tail swept around the front in one smooth curve, cream tip by the paws
    def bez(p0, p1, p2, n=26):
        pts = []
        for s in range(n + 1):
            t = s / n
            pts.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0],
                        (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]))
        return pts

    tail = (bez((cx + 186, 748), (cx + 282, 872), (cx + 52, 942)) +
            bez((cx + 52, 942), (cx - 128, 952), (cx - 222, 878))[1:])
    c.thick_line(tail, 58, INK)
    c.thick_line(tail, 46, CAT)
    for frac in (0.30, 0.48, 0.66, 0.83):          # stripe bands across tail
        j = int(frac * (len(tail) - 2))
        x, y = tail[j]
        dx, dy = tail[j + 1][0] - x, tail[j + 1][1] - y
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d, dx / d
        c.thick_line([(x - nx * 19, y - ny * 19), (x + nx * 19, y + ny * 19)],
                     14, CAT_DARK)
    c.circle(tail[-1][0], tail[-1][1], 20, CREAM)
    # side stripes
    for (sx, sy, ang) in [(cx - 196, 600, 0.5), (cx - 204, 678, 0.35),
                          (cx + 196, 600, -0.5), (cx + 204, 678, -0.35)]:
        c.thick_line([(sx, sy), (sx + 52 * math.sin(ang) * (1 if sx < cx else -1),
                                 sy + 30)], 15, CAT_DARK)
    # front legs + paws, neatly together
    for lx in (cx - 58, cx + 58):
        c.ellipse_o(lx, 792, 44, 118, CAT, 5)
        c.ellipse_o(lx, 902, 52, 34, CREAM, 5)
        for toe in (-18, 0, 18):
            c.thick_line([(lx + toe, 884), (lx + toe, 902)], 5, INK)

    # ears
    c.polygon_o([(cx - 168, 300), (cx - 196, 118), (cx - 52, 196)], CAT, 5)
    c.polygon_o([(cx + 168, 300), (cx + 196, 118), (cx + 52, 196)], CAT, 5)
    c.polygon([(cx - 152, 272), (cx - 172, 160), (cx - 80, 208)], PINK)
    c.polygon([(cx + 152, 272), (cx + 172, 160), (cx + 80, 208)], PINK)
    # head
    c.circle_o(cx, 342, 188, CAT, 5)
    c.ellipse(cx - 150, 420, 62, 52, CAT)           # cheek fluff
    c.ellipse(cx + 150, 420, 62, 52, CAT)
    c.ellipse(cx, 428, 104, 74, CREAM)              # muzzle
    # forehead stripes
    for dx in (-56, 0, 56):
        c.thick_line([(cx + dx, 176), (cx + dx, 226)], 16, CAT_DARK)
    # blush
    c.ellipse(cx - 122, 436, 34, 20, BLUSH)
    c.ellipse(cx + 122, 436, 34, 20, BLUSH)
    # closed, saintly eyes + raised innocent brows
    c.arc(cx - 76, 338, 40, 30, math.radians(15), math.radians(165), 11, INK)
    c.arc(cx + 76, 338, 40, 30, math.radians(15), math.radians(165), 11, INK)
    c.arc(cx - 76, 300, 44, 26, math.radians(200), math.radians(340), 8, CAT_DARK)
    c.arc(cx + 76, 300, 44, 26, math.radians(200), math.radians(340), 8, CAT_DARK)
    # nose + tiny mouth
    c.polygon([(cx - 17, 404), (cx + 17, 404), (cx, 426)], PINK_DARK)
    c.arc(cx - 20, 424, 20, 15, math.radians(10), math.radians(160), 7, INK)
    c.arc(cx + 20, 424, 20, 15, math.radians(20), math.radians(170), 7, INK)
    # whiskers
    for side in (-1, 1):
        for dy, tilt in [(-16, -14), (2, 0), (20, 14)]:
            c.thick_line([(cx + side * 92, 420 + dy),
                          (cx + side * 196, 420 + dy + tilt)], 5, INK)
    # a pepperoni stuck to the left cheek: Exhibit B
    c.circle_o(cx - 128, 392, 30, PEPPERONI, 4)
    c.circle(cx - 138, 382, 6, PEPPERONI_DARK)
    c.circle(cx - 116, 400, 5, PEPPERONI_DARK)
    c.circle(cx - 126, 404, 4, CHEESE_PALE)

    # --- Exhibit A: the cheese strand, mouth to missing slice -------------
    mouth = (cx + 34, 442)
    target = (668, 786)      # lands on the cut edge of the remaining pizza
    c.quad_bezier(mouth, (640, 540), target, 18, 12, CHEESE_DARK)
    c.quad_bezier(mouth, (640, 540), target, 12, 7, CHEESE)
    c.circle(mouth[0], mouth[1], 11, CHEESE)         # blob at the lips
    # a thinner second strand and a drip about to fall
    c.quad_bezier((cx + 22, 450), (600, 590), (702, 806), 6, 3, CHEESE)
    c.circle(625, 640, 12, CHEESE)
    c.polygon([(614, 634), (636, 634), (625, 674)], CHEESE)
    c.circle(625, 674, 9, CHEESE)
    # crumbs on the rug between cat and box
    for (gx, gy, gr) in [(560, 918, 7), (604, 938, 6), (530, 946, 5), (648, 906, 5)]:
        c.circle(gx, gy, gr, CRUST)


def downsample(buf):
    """Box-average the 2x supersampled buffer down to SIZE x SIZE."""
    out = bytearray(SIZE * SIZE * 3)
    for y in range(SIZE):
        row0 = (2 * y) * W * 3
        row1 = (2 * y + 1) * W * 3
        orow = y * SIZE * 3
        for x in range(SIZE):
            i0 = row0 + 6 * x
            i1 = row1 + 6 * x
            o = orow + 3 * x
            for ch in range(3):
                out[o + ch] = (buf[i0 + ch] + buf[i0 + 3 + ch] +
                               buf[i1 + ch] + buf[i1 + 3 + ch] + 2) // 4
    return out


def png_bytes(pixels):
    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)
        raw += pixels[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    canvas = Canvas()
    draw_scene(canvas)
    data = png_bytes(downsample(canvas.buf))
    assert len(data) <= 1024 * 1024, "entry.png over the 1 MiB gate"
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "entry.png"), "wb") as fh:
            fh.write(data)
    except OSError:
        os.makedirs("output", exist_ok=True)
        with open(os.path.join("output", "entry.png"), "wb") as fh:
            fh.write(data)


if __name__ == "__main__":
    main()
