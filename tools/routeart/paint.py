"""The map painter: an illustrated travel map of a route on a 16:9 canvas.

Layers (bottom to top): sea (depth tint, coastal glow, water lines, fine grain), graticule,
land (biome colours blended by distance, procedural relief: ridges along the hand-placed
ranges times ridged noise, hill shading, snow above the snow line, paper grain), lakes, rivers,
coast line, illustrated glyphs (mountain peaks along the crests, trees in the forests, dunes in
the deserts), sea names, the roads of every leg, node medallions with their icons and name
plates, the title cartouche, compass rose, scale bar and legend, a frame with degree ticks.

The roads are drawn in the texture; the engine draws the route driven, the car and the fork
options on top (src/RouteArt.*), with the node and edge positions written by route_art.py.
"""

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy import ndimage

from . import geo

# Palette -------------------------------------------------------------------------------------
SEA_DEEP = np.array([12, 19, 53], float)
SEA_SHALLOW = np.array([24, 105, 163], float)
SEA_GLOW = np.array([77, 220, 235], float)
COAST_LINE = (46, 58, 66)
RIVER = (58, 120, 160)
SNOW = np.array([246, 246, 242], float)
INK = (52, 38, 28)
PAPER = (220, 247, 255)
PAPER_DARK = (214, 196, 160)
ROAD_EDGE = (27, 13, 47)
ROAD_FILL = (255, 156, 54)
GOLD = (255, 203, 77)
GOLD_DARK = (132, 96, 40)
NAVY = (22, 34, 58)
RED = (245, 48, 106)

FONT_FILES = {
    "title": ("bahnschrift.ttf", "arialbi.ttf", "arialbd.ttf"),
    "serif": ("georgia.ttf", "constan.ttf", "arial.ttf"),
    "italic": ("arialbi.ttf", "trebucbi.ttf", "ariali.ttf"),
    "bold": ("trebucbd.ttf", "corbelb.ttf", "arialbd.ttf"),
    "label": ("corbelb.ttf", "trebucbd.ttf", "arialbd.ttf"),
    "plain": ("trebuc.ttf", "corbel.ttf", "arial.ttf"),
}
_FONTS = {}


def font(kind, size):
    key = (kind, int(size))
    if key not in _FONTS:
        f = None
        for name in FONT_FILES[kind]:
            try:
                f = ImageFont.truetype(name, int(size))
                break
            except OSError:
                continue
        _FONTS[key] = f or ImageFont.load_default()
    return _FONTS[key]


# Noise ---------------------------------------------------------------------------------------

def fbm(shape, seed, octaves=6, base=6, persistence=0.55):
    """Fractal noise in 0..1 (upsampled random grids, cubic)."""
    rng = np.random.default_rng(seed)
    H, W = shape
    out = np.zeros(shape)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        n = base * 2 ** o
        gh, gw = max(2, int(n * H / max(H, W)) + 2), max(2, int(n * W / max(H, W)) + 2)
        g = rng.random((gh, gw))
        z = ndimage.zoom(g, (H / (gh - 1.0), W / (gw - 1.0)), order=3, mode="nearest")[:H, :W]
        if z.shape != shape:
            z = np.pad(z, ((0, H - z.shape[0]), (0, W - z.shape[1])), mode="edge")
        out += amp * z
        tot += amp
        amp *= persistence
    out /= tot
    return (out - out.min()) / max(out.max() - out.min(), 1e-9)


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


# Projection ----------------------------------------------------------------------------------

class Projection:
    """lon / lat -> canvas pixels through route_map.project (with the map's latitude warp),
    the land's box fitted into `rect` (x0, y0, x1, y1)."""

    def __init__(self, rm, mapdef, rect, extra_pts=()):
        self.rm = rm
        pts = [rm.project(*p) for land in mapdef["lands"] for p in land] + [rm.project(*p) for p in extra_pts]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.bx0, self.bx1, self.by0, self.by1 = min(xs), max(xs), min(ys), max(ys)
        x0, y0, x1, y1 = rect
        self.s = min((x1 - x0) / (self.bx1 - self.bx0), (y1 - y0) / (self.by1 - self.by0))
        self.ox = x0 + ((x1 - x0) - (self.bx1 - self.bx0) * self.s) / 2
        self.oy = y0 + ((y1 - y0) - (self.by1 - self.by0) * self.s) / 2

    def __call__(self, lon, lat):
        x, y = self.rm.project(lon, lat)
        return (self.ox + (x - self.bx0) * self.s, self.oy + (y - self.by0) * self.s)

    def inverse(self, X, Y):
        """Canvas -> (lon, lat) arrays (latitude warp inverted numerically)."""
        x = (X - self.ox) / self.s + self.bx0
        y = (Y - self.oy) / self.s + self.by0
        lon = x / math.cos(math.radians(self.rm.LAT0)) + self.rm.LON0
        w = self.rm.MAP.get("lat_warp")
        if w:
            lat0d = self.rm._interp(self.rm.LAT0, w[0], w[1])
            drawn = lat0d - y
            lat = np.interp(drawn, w[1], w[0])
            lo = drawn < w[1][0]
            lat = np.where(lo, w[0][0] + (drawn - w[1][0]) * (w[0][1] - w[0][0]) / (w[1][1] - w[1][0]), lat)
            hi = drawn > w[1][-1]
            lat = np.where(hi, w[0][-1] + (drawn - w[1][-1]) * (w[0][-1] - w[0][-2]) / (w[1][-1] - w[1][-2]), lat)
        else:
            lat = self.rm.LAT0 - y
        return lon, lat

    def px_per_deg_lat(self, lat):
        a = self(0 + self.rm.LON0, lat - 0.5)[1]
        b = self(0 + self.rm.LON0, lat + 0.5)[1]
        return abs(a - b)


# Terrain ---------------------------------------------------------------------------------------

def land_mask(proj, mapdef, W, H, ss=2):
    img = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(img)
    for land in mapdef["lands"]:
        d.polygon([(x * ss, y * ss) for x, y in (proj(*p) for p in land)], fill=255)
    lakes = Image.new("L", (W * ss, H * ss), 0)
    dl = ImageDraw.Draw(lakes)
    for lake in mapdef["lakes"]:
        dl.polygon([(x * ss, y * ss) for x, y in (proj(*p) for p in lake)], fill=255)
    land = np.asarray(img.resize((W, H), Image.BILINEAR), float) / 255.0
    lake = np.asarray(lakes.resize((W, H), Image.BILINEAR), float) / 255.0
    return land, lake


def heightfield(proj, feat, land, W, H, seed):
    """Relief 0..1 on land: ridges along the ranges times ridged noise, gentle undulation."""
    h = np.zeros((H, W))
    f = max(W, H) / 2560.0
    rid = fbm((H, W), seed + 1, octaves=6, base=max(6, int(24 * f)), persistence=0.5)
    rid2 = fbm((H, W), seed + 4, octaves=5, base=max(10, int(60 * f)), persistence=0.5)
    ridged = (1.0 - np.abs(2.0 * rid - 1.0)) ** 1.5 * 0.62 + (1.0 - np.abs(2.0 * rid2 - 1.0)) ** 1.5 * 0.38
    warp = fbm((H, W), seed + 2, octaves=4, base=5)
    for k, (line, half, height) in enumerate(feat["ranges"]):
        m = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(m)
        pts = [proj(*p) for p in line]
        if len(pts) == 1:
            x, y = pts[0]
            d.ellipse((x - 1, y - 1, x + 1, y + 1), fill=255)
        else:
            d.line(pts, fill=255, width=2)
        lat = sum(p[1] for p in line) / len(line)
        w = max(half * proj.px_per_deg_lat(lat), 18.0 * f)   # narrow ranges on small-scale maps
        dist = ndimage.distance_transform_edt(np.asarray(m) == 0)
        dist = dist * (0.7 + 0.6 * warp)              # irregular flanks
        crest = np.exp(-(dist / w) ** 2 * 2.4)        # smooth, no rim at the range's edge
        foot = np.exp(-(dist / (w * 2.0)) ** 2 * 2.0)
        h = np.maximum(h, height * crest * (0.2 + 1.0 * ridged)) + 0.1 * height * foot * (0.5 + 0.5 * warp)
    und = fbm((H, W), seed + 3, octaves=6, base=4)
    h = h + 0.05 * und
    coast = ndimage.distance_transform_edt(land > 0.5)
    h *= smoothstep(0, 10, coast)
    return np.clip(h, 0, 1.2) * (land > 0.02)


def biome_colour(proj, feat, W, H, h, seed):
    """Land colour: biome blobs blended with Gaussian weights (organic borders by a domain
    warp), raised land towards the biome's upland colour."""
    ys, xs = np.mgrid[0:H:4, 0:W:4]
    lon, lat = proj.inverse(xs.astype(float), ys.astype(float))
    n1 = fbm(xs.shape, seed + 11, octaves=4, base=4) - 0.5
    n2 = fbm(xs.shape, seed + 12, octaves=4, base=4) - 0.5
    lon = lon + n1 * 5.0
    lat = lat + n2 * 4.0
    base_lo, base_hi = geo.BIOMES[feat["base"]]
    wsum = np.full(xs.shape, 0.15)
    lo = np.array(base_lo, float)[None, None] * wsum[..., None]
    hi = np.array(base_hi, float)[None, None] * wsum[..., None]
    coslat = math.cos(math.radians(proj.rm.LAT0))
    for blon, blat, r, b in feat["biomes"]:
        d2 = (((lon - blon) * coslat) ** 2 + (lat - blat) ** 2) / (r * r)
        w = np.exp(-d2 * 0.9)
        c_lo, c_hi = geo.BIOMES[b]
        lo += np.array(c_lo, float)[None, None] * w[..., None]
        hi += np.array(c_hi, float)[None, None] * w[..., None]
        wsum += w
    lo /= wsum[..., None]
    hi /= wsum[..., None]
    up = lambda a: np.stack([ndimage.zoom(a[..., c], (H / a.shape[0], W / a.shape[1]), order=1)[:H, :W]
                             for c in range(3)], 2)
    lo, hi = up(lo), up(hi)
    t = smoothstep(0.08, 0.55, h)[..., None]
    return lo * (1 - t) + hi * t


def shade(h, scale=3.2):
    gy, gx = np.gradient(h * scale * 40.0)
    n = np.stack([-gx, -gy, np.ones_like(h)], 2)
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    L = np.array([-0.62, -0.58, 0.53])
    L /= np.linalg.norm(L)
    return n @ L


# Drawing helpers ---------------------------------------------------------------------------------

def densify(pts, step=6.0):
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / step))
        for k in range(1, n + 1):
            t = k / n
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def chaikin(pts, it=3):
    for _ in range(it):
        q = [pts[0]]
        for a, b in zip(pts[:-1], pts[1:]):
            q.append((0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]))
            q.append((0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]))
        q.append(pts[-1])
        pts = q
    return pts


def meander(pts, rng, amp=3.0, step=7.0):
    pts = densify(chaikin(pts, 2), step)
    out = []
    ph = rng.uniform(0, 6.28)
    for k, p in enumerate(pts):
        if 0 < k < len(pts) - 1:
            a, b = pts[k - 1], pts[k + 1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            n = math.hypot(dx, dy) or 1.0
            off = amp * (math.sin(k * 0.55 + ph) * 0.6 + math.sin(k * 1.7 + ph * 2) * 0.4) + rng.normal(0, amp * 0.15)
            out.append((p[0] - dy / n * off, p[1] + dx / n * off))
        else:
            out.append(p)
    return out


def poly_width_line(draw, pts, w0, w1, fill):
    n = len(pts)
    for k in range(n - 1):
        t = k / max(1, n - 2)
        w = w0 + (w1 - w0) * t
        draw.line([pts[k], pts[k + 1]], fill=fill, width=max(1, int(round(w))))
        r = w / 2.0
        if r >= 1.2:
            x, y = pts[k + 1]
            draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def curve(a, b, bend=0.12, n=40):
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    dx, dy = b[0] - a[0], b[1] - a[1]
    c = (mx - dy * bend, my + dx * bend)
    return [((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0],
             (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]) for t in (k / n for k in range(n + 1))]


def trim(pts, r0, r1):
    """Polyline without its first r0 and last r1 pixels (medallion radii)."""
    def cut(p, r):
        acc = 0.0
        for k in range(len(p) - 1):
            seg = math.hypot(p[k + 1][0] - p[k][0], p[k + 1][1] - p[k][1])
            if acc + seg >= r:
                t = (r - acc) / max(seg, 1e-9)
                q = (p[k][0] + (p[k + 1][0] - p[k][0]) * t, p[k][1] + (p[k + 1][1] - p[k][1]) * t)
                return [q] + p[k + 1:]
            acc += seg
        return p[-1:]
    out = cut(pts, r0)
    return cut(out[::-1], r1)[::-1]


# Glyphs ----------------------------------------------------------------------------------------

def mountain_glyph(d, x, y, size, snow, rng, light=(232, 214, 176), dark=(150, 124, 92)):
    """A peak: lit west face, shaded east face, optional snow cap, ink outline; (x, y) = base
    centre."""
    w = size * rng.uniform(0.9, 1.25)
    hgt = size * rng.uniform(0.75, 1.0)
    ax = x + rng.uniform(-0.12, 0.12) * w
    apex = (ax, y - hgt)
    left, right = (x - w / 2, y), (x + w / 2, y)
    mid = (ax + rng.uniform(-0.05, 0.12) * w, y)
    d.polygon([left, apex, mid], fill=light)
    d.polygon([mid, apex, right], fill=dark)
    if snow:
        k = 0.36
        sl = (apex[0] + (left[0] - apex[0]) * k, apex[1] + (left[1] - apex[1]) * k)
        sr = (apex[0] + (right[0] - apex[0]) * k, apex[1] + (right[1] - apex[1]) * k)
        sm = (apex[0] + (mid[0] - apex[0]) * k * 0.8, apex[1] + (mid[1] - apex[1]) * k * 1.15)
        d.polygon([sl, apex, sm], fill=(250, 250, 246))
        d.polygon([sm, apex, sr], fill=(204, 214, 224))
    d.line([left, apex, right], fill=INK, width=max(1, int(size / 14)), joint="curve")


def tree_glyph(d, x, y, size, kind, rng):
    if kind == "conifer":
        c = (62, 104, 74)
        d.polygon([(x - size * 0.32, y), (x, y - size), (x + size * 0.32, y)], fill=c)
        d.polygon([(x, y - size), (x + size * 0.32, y), (x + size * 0.05, y)], fill=(48, 84, 60))
    else:
        c = (76, 128, 70) if kind == "broad" else (54, 120, 70)
        r = size * 0.36
        d.line([(x, y), (x, y - size * 0.45)], fill=(96, 72, 50), width=max(1, int(size / 9)))
        d.ellipse((x - r, y - size * 0.45 - r * 1.6, x + r, y - size * 0.45 + r * 0.2), fill=c)
        d.ellipse((x - r * 0.1, y - size * 0.45 - r * 1.3, x + r, y - size * 0.45 + r * 0.1), fill=tuple(int(v * 0.84) for v in c))


def dune_glyph(d, x, y, size):
    d.arc((x - size, y - size * 0.45, x + size, y + size * 0.45), 200, 340, fill=(190, 150, 96), width=max(1, int(size / 6)))


# Medallions ------------------------------------------------------------------------------------

BIOME_SKY = {
    "desert": ((246, 214, 160), (220, 178, 112)), "steppe": ((214, 226, 214), (196, 182, 120)),
    "jungle": ((196, 232, 214), (70, 140, 84)), "savanna": ((250, 220, 160), (196, 160, 90)),
    "tundra": ((214, 230, 244), (236, 240, 244)), "highland": ((198, 222, 242), (132, 150, 120)),
    "forest": ((206, 228, 236), (98, 140, 92)), "coast": ((196, 228, 244), (82, 150, 180)),
    "city": ((226, 222, 238), (150, 150, 160)), "farmland": ((214, 232, 236), (150, 180, 104)),
}


def medallion(icon, radius, biome="farmland", ring=GOLD, ring_dark=GOLD_DARK, ss=3, pop=0.22, number=None,
              flag=False):
    """RGBA image of a round badge: ring, a little landscape (sky, ground) and the icon in
    front; the icon may rise above the ring (pop). Size: 2 * radius * (1 + pop) square, centre
    of the disc at (radius * (1 + pop), radius * (1 + pop))."""
    R = radius * ss
    S = int(round(2 * R * (1 + pop)))
    cx = cy = S / 2
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # drop shadow
    sh = Image.new("L", (S, S), 0)
    ImageDraw.Draw(sh).ellipse((cx - R + R * 0.06, cy - R + R * 0.1, cx + R + R * 0.06, cy + R + R * 0.1), fill=150)
    sh = sh.filter(ImageFilter.GaussianBlur(R * 0.08))
    img.paste((10, 8, 6, 255), (0, 0), sh)
    # ring
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=INK)
    r1 = R * 0.965
    d.ellipse((cx - r1, cy - r1, cx + r1, cy + r1), fill=ring_dark)
    r2 = R * 0.93
    d.ellipse((cx - r2, cy - r2, cx + r2, cy + r2), fill=ring)
    # ring highlight (upper left)
    hl = Image.new("L", (S, S), 0)
    ImageDraw.Draw(hl).arc((cx - r2 * 0.97, cy - r2 * 0.97, cx + r2 * 0.97, cy + r2 * 0.97), 150, 290, fill=255,
                           width=int(R * 0.045))
    img.paste((255, 240, 200, 255), (0, 0), hl.filter(ImageFilter.GaussianBlur(R * 0.01)))
    r3 = R * 0.82
    d.ellipse((cx - r3 - R * 0.02, cy - r3 - R * 0.02, cx + r3 + R * 0.02, cy + r3 + R * 0.02), fill=ring_dark)
    # inner landscape
    sky_top, ground = BIOME_SKY.get(biome, BIOME_SKY["farmland"])
    inner = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    yy = np.linspace(0, 1, S)[:, None]
    top = np.array(sky_top, float)
    sky = top * (1 - yy * 0.35) + np.array([255, 250, 240], float) * yy * 0.35
    arr = np.broadcast_to(sky[:, None, :], (S, S, 3)).copy()
    # ground ellipse in the lower part
    Y, X = np.mgrid[0:S, 0:S]
    gnd = (((X - cx) / (r3 * 1.6)) ** 2 + ((Y - (cy + r3 * 1.05)) / (r3 * 0.62)) ** 2) < 1.0
    arr[gnd] = np.array(ground, float) * 0.92
    gnd2 = (((X - cx + r3 * 0.5) / (r3 * 1.3)) ** 2 + ((Y - (cy + r3 * 1.2)) / (r3 * 0.6)) ** 2) < 1.0
    arr[gnd2] = np.array(ground, float) * 0.8
    inner = Image.fromarray(np.concatenate([arr, np.full((S, S, 1), 255.0)], 2).astype(np.uint8), "RGBA")
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse((cx - r3, cy - r3, cx + r3, cy + r3), fill=255)
    img.paste(inner, (0, 0), mask)
    # the icon: bottom inside the disc, the top may rise over the ring
    if icon is not None:
        ic = Image.fromarray(icon, "RGBA") if isinstance(icon, np.ndarray) else icon
        bb = ic.getbbox()
        if bb:
            ic = ic.crop(bb)
            iw, ih = ic.size
            box_w, box_h = r3 * 1.62, r3 * (1.55 + pop * 1.6)
            k = min(box_w / iw, box_h / ih)
            ic = ic.resize((max(1, int(iw * k)), max(1, int(ih * k))), Image.LANCZOS)
            px = int(cx - ic.size[0] / 2)
            py = int(cy + r3 * 0.68 - ic.size[1])
            # inside the disc below the centre line, free above it
            m = Image.new("L", (S, S), 0)
            md = ImageDraw.Draw(m)
            md.ellipse((cx - r3, cy - r3, cx + r3, cy + r3), fill=255)
            md.rectangle((0, 0, S, cy - r3 * 0.15), fill=255)
            layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            layer.paste(ic, (px, py), ic)
            la = np.asarray(layer).copy()
            la[..., 3] = (la[..., 3].astype(float) * np.asarray(m) / 255.0).astype(np.uint8)
            img = Image.alpha_composite(img, Image.fromarray(la, "RGBA"))
            d = ImageDraw.Draw(img)
    if number is not None:
        br = R * 0.24
        bx, by = cx + R * 0.68, cy + R * 0.68
        d.ellipse((bx - br, by - br, bx + br, by + br), fill=INK)
        d.ellipse((bx - br * 0.86, by - br * 0.86, bx + br * 0.86, by + br * 0.86), fill=NAVY)
        d.text((bx, by + br * 0.04), str(number), font=font("title", br * 1.25), fill=(255, 236, 190), anchor="mm")
    if flag:
        # chequered pennant on the ring's upper right
        fx, fy = cx + R * 0.62, cy - R * 0.92
        d.line([(fx, fy), (fx, fy + R * 0.62)], fill=INK, width=int(R * 0.05))
        cs = R * 0.12
        for i in range(3):
            for j in range(2):
                col = (250, 250, 250) if (i + j) % 2 == 0 else (24, 24, 24)
                d.rectangle((fx + i * cs, fy + j * cs, fx + (i + 1) * cs, fy + (j + 1) * cs), fill=col)
        d.rectangle((fx, fy, fx + 3 * cs, fy + 2 * cs), outline=INK, width=max(1, int(R * 0.018)))
    if ss != 1:
        img = img.resize((S // ss, S // ss), Image.LANCZOS)
    return img


def star_icon(size=512):
    """Start emblem: a chequered flag over a gold star (our own drawing)."""
    S = size
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy, r = S * 0.5, S * 0.58, S * 0.36
    star = [(cx + (r if k % 2 == 0 else r * 0.45) * math.cos(math.radians(-90 + 36 * k)),
             cy + (r if k % 2 == 0 else r * 0.45) * math.sin(math.radians(-90 + 36 * k))) for k in range(10)]
    d.polygon(star, fill=(255, 206, 70), outline=INK, width=int(S * 0.02))
    # flag pole and chequered cloth
    px, py = S * 0.32, S * 0.08
    d.line([(px, py), (px, S * 0.92)], fill=INK, width=int(S * 0.035))
    cs = S * 0.07
    for i in range(5):
        for j in range(4):
            wave = math.sin(i * 0.9) * S * 0.02
            col = (250, 250, 250) if (i + j) % 2 == 0 else (28, 28, 28)
            d.polygon([(px + i * cs, py + j * cs + wave), (px + (i + 1) * cs, py + j * cs + math.sin((i + 1) * 0.9) * S * 0.02),
                       (px + (i + 1) * cs, py + (j + 1) * cs + math.sin((i + 1) * 0.9) * S * 0.02),
                       (px + i * cs, py + (j + 1) * cs + wave)], fill=col)
    return np.asarray(img)


def ribbon(d, x, y, text, fnt, fill=PAPER, ink=INK, edge=GOLD_DARK, anchor="mt", pad=10, tails=True):
    """A name plate: a ribbon banner with notched tails; (x, y) = anchor of the text box.
    Returns the box drawn."""
    tw = d.textlength(text, font=fnt)
    asc, desc = fnt.getmetrics()
    th = asc + desc
    w, h = tw + 2 * pad, th + pad * 0.7
    if anchor == "mt":
        x0, y0 = x - w / 2, y
    elif anchor == "mb":
        x0, y0 = x - w / 2, y - h
    elif anchor == "lm":
        x0, y0 = x, y - h / 2
    else:   # "rm"
        x0, y0 = x - w, y - h / 2
    x1, y1 = x0 + w, y0 + h
    if tails:
        t = h * 0.42
        dk = tuple(int(c * 0.78) for c in fill)
        d.polygon([(x0 - t * 1.4, y0 + h * 0.18), (x0 + 4, y0 + h * 0.18), (x0 + 4, y1 + h * 0.18),
                   (x0 - t * 1.4, y1 + h * 0.18), (x0 - t * 0.7, y0 + h * 0.68)], fill=dk, outline=edge)
        d.polygon([(x1 + t * 1.4, y0 + h * 0.18), (x1 - 4, y0 + h * 0.18), (x1 - 4, y1 + h * 0.18),
                   (x1 + t * 1.4, y1 + h * 0.18), (x1 + t * 0.7, y0 + h * 0.68)], fill=dk, outline=edge)
    d.rounded_rectangle((x0, y0, x1, y1), radius=h * 0.18, fill=fill, outline=edge, width=2)
    d.text((x0 + w / 2, y0 + h / 2 + 1), text, font=fnt, fill=ink, anchor="mm")
    return (x0 - (h * 0.6 if tails else 0), y0, x1 + (h * 0.6 if tails else 0), y1 + h * 0.18)


def compass(size):
    S = int(size)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = S / 2
    R = S * 0.46
    d.ellipse((c - R, c - R, c + R, c + R), outline=INK, width=max(2, S // 90))
    d.ellipse((c - R * 0.9, c - R * 0.9, c + R * 0.9, c + R * 0.9), outline=INK, width=max(1, S // 160))
    for k in range(72):
        a = math.radians(k * 5)
        r0 = R * (0.9 if k % 2 else 0.84)
        d.line([(c + r0 * math.sin(a), c - r0 * math.cos(a)), (c + R * 0.9 * math.sin(a), c - R * 0.9 * math.cos(a))],
               fill=INK, width=1)
    for k, (L, wid) in enumerate([(R * 0.62, 0.11), (R * 0.95, 0.15)] * 1):
        pass
    for k in range(8):
        a = math.radians(k * 45 + (22.5 if False else 0))
        L = R * (0.98 if k % 2 == 0 else 0.6)
        wd = R * (0.16 if k % 2 == 0 else 0.11)
        tip = (c + L * math.sin(a), c - L * math.cos(a))
        lft = (c + wd * math.sin(a - math.pi / 2), c - wd * math.cos(a - math.pi / 2))
        rgt = (c + wd * math.sin(a + math.pi / 2), c - wd * math.cos(a + math.pi / 2))
        d.polygon([(c, c), lft, tip], fill=PAPER if k % 2 == 0 else PAPER_DARK, outline=INK)
        d.polygon([(c, c), tip, rgt], fill=INK if k % 2 == 0 else (120, 96, 70), outline=INK)
    d.ellipse((c - R * 0.07, c - R * 0.07, c + R * 0.07, c + R * 0.07), fill=GOLD, outline=INK)
    f = font("title", S * 0.15)
    d.text((c, c - R * 1.0 - S * 0.0), "N", font=f, fill=RED, anchor="md", stroke_width=2, stroke_fill=PAPER)
    return img
