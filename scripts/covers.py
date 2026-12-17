"""Cover illustrations, one per college theme, drawn with Pillow (no outside images).

Each motif draws into a box on the right of the cover (on the left for Arabic covers) in the
theme's accent colour. `rnd` is seeded by the work, so covers of one college share a look but are
not identical. Themes and their accent colours are set in config.yml (site.cover_themes).
"""
from __future__ import annotations

import math


def _a(c, alpha):
    return tuple(c) + (int(alpha),)


def _rot(points, cx, cy, ang):
    ca, sa = math.cos(ang), math.sin(ang)
    return [(cx + (x - cx) * ca - (y - cy) * sa, cy + (x - cx) * sa + (y - cy) * ca) for x, y in points]


def _rounded_rect_pts(cx, cy, w, h, r, n=8):
    """Corner-rounded rectangle as a polygon (so it can be rotated)."""
    pts = []
    for qx, qy, a0 in ((w / 2 - r, -h / 2 + r, -90), (w / 2 - r, h / 2 - r, 0),
                       (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180)):
        for k in range(n + 1):
            t = math.radians(a0 + 90 * k / n)
            pts.append((cx + qx + r * math.cos(t), cy + qy + r * math.sin(t)))
    return pts


def _quad(p0, p1, p2, n=24):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]) for t in (i / n for i in range(n + 1))]


# ----------------------------------------------------------------------------- motifs
def business(d, box, c, rnd, S):
    """Rising bar chart with a trend line and arrow."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    for k in range(5):  # faint grid
        y = y1 - h * k / 4
        d.line([x0, y, x1, y], fill=_a(c, 28), width=S)
    n, gap = 6, w * 0.035
    bw = (w - gap * (n - 1)) / n
    tops = []
    level = rnd.uniform(0.18, 0.28)
    for i in range(n):
        level = min(0.92, level + rnd.uniform(0.06, 0.17))
        bx = x0 + i * (bw + gap)
        top = y1 - h * level
        d.rounded_rectangle([bx, top, bx + bw, y1], radius=int(6 * S), fill=_a(c, 70 + 22 * i))
        tops.append((bx + bw / 2, top - 26 * S))
    d.line(tops, fill=_a(c, 255), width=int(6 * S), joint="curve")
    for x, y in tops:
        d.ellipse([x - 9 * S, y - 9 * S, x + 9 * S, y + 9 * S], fill=_a(c, 255))
    (xa, ya), (xb, yb) = tops[-2], tops[-1]
    ang = math.atan2(yb - ya, xb - xa)
    tip = (xb + math.cos(ang) * 46 * S, yb + math.sin(ang) * 46 * S)
    d.line([(xb, yb), tip], fill=_a(c, 255), width=int(6 * S))
    head = [(tip[0] + math.cos(ang) * 22 * S, tip[1] + math.sin(ang) * 22 * S),
            (tip[0] + math.cos(ang + 2.4) * 26 * S, tip[1] + math.sin(ang + 2.4) * 26 * S),
            (tip[0] + math.cos(ang - 2.4) * 26 * S, tip[1] + math.sin(ang - 2.4) * 26 * S)]
    d.polygon(head, fill=_a(c, 255))


def dentistry(d, box, c, rnd, S):
    """A dental arch seen from above, with a large tooth outline behind it."""
    x0, y0, x1, y1 = box
    cx, w, h = (x0 + x1) / 2, x1 - x0, y1 - y0
    # large tooth (crown + two roots) as a soft backdrop
    tw, th = w * 0.46, h * 0.80
    tx, ty = cx, y0 + h * 0.48
    crown_top = ty - th / 2
    pts = []
    pts += _quad((tx - tw / 2, crown_top + th * 0.30), (tx - tw / 2, crown_top - th * 0.05),
                 (tx - tw * 0.18, crown_top + th * 0.04))
    pts += _quad((tx - tw * 0.18, crown_top + th * 0.04), (tx, crown_top + th * 0.14), (tx + tw * 0.18, crown_top + th * 0.04))[1:]
    pts += _quad((tx + tw * 0.18, crown_top + th * 0.04), (tx + tw / 2, crown_top - th * 0.05),
                 (tx + tw / 2, crown_top + th * 0.30))[1:]
    pts += _quad((tx + tw / 2, crown_top + th * 0.30), (tx + tw * 0.46, crown_top + th * 0.62),
                 (tx + tw * 0.30, crown_top + th))[1:]
    pts += _quad((tx + tw * 0.30, crown_top + th), (tx + tw * 0.16, crown_top + th * 0.98),
                 (tx + tw * 0.08, crown_top + th * 0.62))[1:]
    pts += _quad((tx + tw * 0.08, crown_top + th * 0.62), (tx, crown_top + th * 0.52),
                 (tx - tw * 0.08, crown_top + th * 0.62))[1:]
    pts += _quad((tx - tw * 0.08, crown_top + th * 0.62), (tx - tw * 0.16, crown_top + th * 0.98),
                 (tx - tw * 0.30, crown_top + th))[1:]
    pts += _quad((tx - tw * 0.30, crown_top + th), (tx - tw * 0.46, crown_top + th * 0.62),
                 (tx - tw / 2, crown_top + th * 0.30))[1:]
    d.polygon(pts, fill=_a(c, 34))
    d.line(pts + [pts[0]], fill=_a(c, 150), width=int(5 * S), joint="curve")
    # dental arch: 14 teeth along a U, molars wider at the back
    n = 14
    ax, ay, aw, ah = cx, y0 + h * 0.10, w * 0.40, h * 0.78
    for i in range(n):
        t = -1 + 2 * i / (n - 1)
        px, py = ax + aw * math.sin(t * math.pi / 2 * 0.98), ay + ah * (1 - math.cos(t * math.pi / 2 * 0.98)) ** 0.9
        dx = aw * math.pi / 2 * math.cos(t * math.pi / 2)
        dy = ah * math.pi / 2 * math.sin(t * math.pi / 2)
        ang = math.atan2(dy, dx) if abs(t) > 0.01 else 0
        size = 1 - 0.55 * math.cos(t * math.pi / 2) ** 2  # small at the front, large at the back
        tw2, th2 = (34 + 34 * size) * S, (38 + 26 * size) * S
        poly = _rot(_rounded_rect_pts(px, py, tw2, th2, min(tw2, th2) * 0.42), px, py, ang)
        d.polygon(poly, fill=_a(c, 235), outline=_a((31, 31, 31), 255))


def media(d, box, c, rnd, S):
    """Broadcast arcs from a source, a play button and a sound wave."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    sx, sy = x0 + w * 0.12, y0 + h * 0.62
    for k in range(5):
        r = (70 + k * 62) * S
        d.arc([sx - r, sy - r, sx + r, sy + r], -62, 62, fill=_a(c, 230 - k * 38), width=int(7 * S))
    d.ellipse([sx - 18 * S, sy - 18 * S, sx + 18 * S, sy + 18 * S], fill=_a(c, 255))
    px, py, pr = x0 + w * 0.70, y0 + h * 0.30, h * 0.20
    d.ellipse([px - pr, py - pr, px + pr, py + pr], outline=_a(c, 255), width=int(7 * S), fill=_a(c, 40))
    tri = [(px - pr * 0.32, py - pr * 0.48), (px - pr * 0.32, py + pr * 0.48), (px + pr * 0.52, py)]
    d.polygon(tri, fill=_a(c, 255))
    base, bars = y0 + h * 0.90, 22
    for i in range(bars):
        bx = x0 + w * 0.40 + i * (w * 0.58 / bars)
        bh = (0.25 + 0.75 * abs(math.sin(i * 0.7 + rnd.uniform(0, 1)))) * h * 0.16
        d.rounded_rectangle([bx, base - bh, bx + 8 * S, base + bh], radius=int(4 * S), fill=_a(c, 200))


def law(d, box, c, rnd, S):
    """Scales of justice in front of a classical portico."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    cx = (x0 + x1) / 2
    # portico (faint)
    top, bottom = y0 + h * 0.20, y1 - h * 0.02
    d.polygon([(x0 + w * 0.06, top), (cx, y0 + h * 0.02), (x1 - w * 0.06, top)], fill=_a(c, 40))
    for i in range(6):
        colx = x0 + w * 0.12 + i * (w * 0.76 / 5)
        d.rectangle([colx - 13 * S, top + 18 * S, colx + 13 * S, bottom - 22 * S], fill=_a(c, 38))
    d.rectangle([x0 + w * 0.04, bottom - 22 * S, x1 - w * 0.04, bottom], fill=_a(c, 46))
    # scales
    tilt = math.radians(rnd.uniform(-7, 7))
    py0, py1 = y0 + h * 0.20, y1 - h * 0.12
    d.rectangle([cx - 7 * S, py0, cx + 7 * S, py1], fill=_a(c, 255))
    d.polygon([(cx - 70 * S, py1 + 26 * S), (cx + 70 * S, py1 + 26 * S), (cx + 30 * S, py1), (cx - 30 * S, py1)],
              fill=_a(c, 255))
    arm = w * 0.36
    ends = [(cx - arm * math.cos(tilt), py0 + 20 * S - arm * math.sin(tilt)),
            (cx + arm * math.cos(tilt), py0 + 20 * S + arm * math.sin(tilt))]
    d.line([ends[0], ends[1]], fill=_a(c, 255), width=int(8 * S))
    d.ellipse([cx - 16 * S, py0 - 6 * S, cx + 16 * S, py0 + 26 * S], fill=_a(c, 255))
    for ex, ey in ends:
        drop = h * 0.36
        pw = w * 0.15
        d.line([(ex, ey), (ex - pw, ey + drop)], fill=_a(c, 220), width=int(3 * S))
        d.line([(ex, ey), (ex + pw, ey + drop)], fill=_a(c, 220), width=int(3 * S))
        d.chord([ex - pw - 6 * S, ey + drop - pw * 0.55, ex + pw + 6 * S, ey + drop + pw * 0.55], 0, 180,
                fill=_a(c, 255))


def technology(d, box, c, rnd, S):
    """Circuit board: a chip with pins and right-angled traces ending in pads."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    cx, cy = x0 + w * 0.55, y0 + h * 0.50
    cs = h * 0.30
    grid = 26 * S
    traces = []
    for side in range(4):
        for k in range(5):
            off = (k - 2) * cs / 3.2
            if side == 0:
                p = [(cx - cs / 2, cy + off)]
                dirx, diry = -1, 0
            elif side == 1:
                p = [(cx + cs / 2, cy + off)]
                dirx, diry = 1, 0
            elif side == 2:
                p = [(cx + off, cy - cs / 2)]
                dirx, diry = 0, -1
            else:
                p = [(cx + off, cy + cs / 2)]
                dirx, diry = 0, 1
            x, y = p[0]
            for step in range(rnd.randint(2, 4)):
                L = grid * rnd.randint(1, 4)
                x, y = x + dirx * L, y + diry * L
                p.append((x, y))
                if rnd.random() < 0.6:  # turn 45° towards one side
                    turn = rnd.choice([-1, 1])
                    dx, dy = (dirx - turn * diry, diry + turn * dirx)
                    L = grid * rnd.randint(1, 2)
                    x, y = x + dx * L, y + dy * L
                    p.append((x, y))
            p = [(min(max(px, x0), x1), min(max(py, y0), y1)) for px, py in p]
            traces.append(p)
    for p in traces:
        d.line(p, fill=_a(c, 170), width=int(4 * S), joint="curve")
        ex, ey = p[-1]
        d.ellipse([ex - 9 * S, ey - 9 * S, ex + 9 * S, ey + 9 * S], outline=_a(c, 255), width=int(4 * S))
    d.rounded_rectangle([cx - cs / 2, cy - cs / 2, cx + cs / 2, cy + cs / 2], radius=int(10 * S),
                        fill=(31, 31, 31, 255), outline=_a(c, 255), width=int(6 * S))
    ins = cs * 0.22
    d.rounded_rectangle([cx - cs / 2 + ins, cy - cs / 2 + ins, cx + cs / 2 - ins, cy + cs / 2 - ins],
                        radius=int(6 * S), fill=_a(c, 90))


def humanities(d, box, c, rnd, S, glyph_font=None):
    """An open book with lines of text and letters from several scripts rising from it."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    cx, base = (x0 + x1) / 2, y1 - h * 0.08
    pw, ph = w * 0.42, h * 0.40
    for sgn in (-1, 1):
        outer_top = (cx + sgn * pw, base - ph)
        page = _quad((cx, base - ph + 20 * S), (cx + sgn * pw * 0.5, base - ph - 30 * S), outer_top)
        page += [(cx + sgn * pw, base), *reversed(_quad((cx, base + 14 * S), (cx + sgn * pw * 0.5, base - 18 * S),
                                                        (cx + sgn * pw, base)))]
        d.polygon(page, fill=_a(c, 60), outline=_a(c, 255))
        d.line(page + [page[0]], fill=_a(c, 255), width=int(5 * S), joint="curve")
        for k in range(5):
            f = 0.22 + k * 0.14
            ly = base - ph * (1 - f)
            d.line([(cx + sgn * pw * 0.12, ly + 6 * S), (cx + sgn * pw * (0.86 - 0.08 * (k == 4)), ly - 4 * S)],
                   fill=_a(c, 150), width=int(4 * S))
    d.line([(cx, base - ph + 20 * S), (cx, base + 14 * S)], fill=_a(c, 255), width=int(5 * S))
    if glyph_font:
        glyphs = ["A", "ب", "Ω", "ع", "Ж", "ق", "λ", "ض", "§", "&"]
        rnd.shuffle(glyphs)
        n = 5
        for i, g in enumerate(glyphs[:n]):  # evenly spaced on an arc rising from the pages
            f = i / (n - 1)
            gx = cx - w * 0.40 + f * w * 0.76 + rnd.uniform(-6, 6) * S
            gy = y0 + h * 0.06 + ((f - 0.5) * 2) ** 2 * h * 0.16 + rnd.uniform(-6, 6) * S
            glyph_font(d, (gx, gy), g, _a(c, 245 - abs(f - 0.5) * 90))


def pharmacy(d, box, c, rnd, S):
    """Molecule rings (benzene-style hexagons) and capsules."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    r = h * 0.13
    start = (x0 + w * 0.34, y0 + h * 0.36)
    centres = [start]
    dirs = [math.radians(a) for a in (30, -30, 90, 30)]
    for k in range(3):
        a = dirs[k] + rnd.choice([0, math.radians(60)]) * (k == 2)
        px, py = centres[-1]
        centres.append((px + math.sqrt(3) * r * math.cos(a), py + math.sqrt(3) * r * math.sin(a)))
    for i, (hx, hy) in enumerate(centres):
        pts = [(hx + r * math.cos(math.radians(60 * k + 30)), hy + r * math.sin(math.radians(60 * k + 30)))
               for k in range(6)]
        d.polygon(pts, fill=_a(c, 30))
        d.line(pts + [pts[0]], fill=_a(c, 255), width=int(6 * S), joint="curve")
        for k in (0, 2, 4):  # inner double bonds
            a, b = pts[k], pts[(k + 1) % 6]
            ia = (hx + (a[0] - hx) * 0.72, hy + (a[1] - hy) * 0.72)
            ib = (hx + (b[0] - hx) * 0.72, hy + (b[1] - hy) * 0.72)
            d.line([ia, ib], fill=_a(c, 200), width=int(4 * S))
        # a side group on some vertices
        if i % 2 == 0:
            vx, vy = pts[5]
            ex, ey = vx + r * 0.75, vy - r * 0.45
            d.line([(vx, vy), (ex, ey)], fill=_a(c, 220), width=int(5 * S))
            d.ellipse([ex - 11 * S, ey - 11 * S, ex + 11 * S, ey + 11 * S], fill=_a(c, 255))
    for k, (px, py, ang) in enumerate([(x0 + w * 0.80, y0 + h * 0.78, -35), (x0 + w * 0.10, y0 + h * 0.84, 20)]):
        cw, ch = w * (0.28 - 0.06 * k), h * (0.12 - 0.02 * k)
        half = _rounded_rect_pts(px, py, cw, ch, ch / 2)
        rot = _rot(half, px, py, math.radians(ang))
        d.polygon(rot, fill=_a(c, 255))
        left = [(x, y) for x, y in _rounded_rect_pts(px - cw / 4, py, cw / 2, ch, ch / 2)]
        d.polygon(_rot([(min(x, px), y) for x, y in left], px, py, math.radians(ang)), fill=(255, 255, 255, 235))


def network(d, box, c, rnd, S):
    """The original network motif, used when a work has no college or discipline theme."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hh = y1 - y0
    nodes = []
    for _ in range(34):
        ang, rad = rnd.uniform(0, 2 * math.pi), abs(rnd.gauss(0, 0.30)) * hh
        nodes.append((cx + math.cos(ang) * rad * 1.15, cy + math.sin(ang) * rad))
    for i, a in enumerate(nodes):
        for _, j in sorted((math.dist(a, q), j) for j, q in enumerate(nodes) if j != i)[:3]:
            d.line([a, nodes[j]], fill=_a(c, 110), width=2 * S)
    for x, y in nodes:
        r = rnd.choice([4, 5, 7, 10]) * S
        d.ellipse([x - r, y - r, x + r, y + r], fill=_a(c, rnd.choice([140, 190, 240])))


MOTIFS = {"business": business, "dentistry": dentistry, "media": media, "law": law, "technology": technology,
          "humanities": humanities, "pharmacy": pharmacy, "network": network}
