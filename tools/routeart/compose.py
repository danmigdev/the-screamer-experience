"""Composition of the illustrated maps: the full map (start / finish screens, 16:9 canvas with
the cartouche, compass, scale bar and legend) and the progress map (the land only, no labels),
plus the node and edge positions for the engine."""

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

from . import geo
from . import paint as P


class Node:
    def __init__(self, id, lon, lat, name, region, kind, stage, label=None, sub=None):
        self.id, self.lon, self.lat = id, lon, lat
        self.name, self.region, self.kind, self.stage = name, region, kind, stage
        self.label = label or name
        self.sub = sub
        self.biome = geo.region_biome(region + " " + name)
        self.x = self.y = 0.0
        self.r = 0.0


# ---------------------------------------------------------------------------------------------
# Layout helpers

def relax(nodes, rect, gap=10.0, iters=400):
    """Pushes overlapping medallions apart (pairwise), with a weak pull back to their places
    on the map, inside rect."""
    ax = np.array([[n.x, n.y] for n in nodes], float)
    pos = ax.copy()
    r = np.array([n.r for n in nodes], float)
    x0, y0, x1, y1 = rect
    for it in range(iters):
        moved = 0.0
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                d = pos[j] - pos[i]
                dist = math.hypot(*d)
                need = r[i] + r[j] + gap
                if dist < need:
                    if dist < 1e-6:
                        d = np.array([0.0, 1.0])
                        dist = 1e-6
                    push = (need - dist) / 2 * d / dist
                    pos[i] -= push * 0.9
                    pos[j] += push * 0.9
                    moved += need - dist
        pos += (ax - pos) * 0.02
        pos[:, 0] = np.clip(pos[:, 0], x0 + r, x1 - r)
        pos[:, 1] = np.clip(pos[:, 1], y0 + r, y1 - r)
        if moved < 0.5 and it > 20:
            break
    for n, p in zip(nodes, pos):
        n.x, n.y = float(p[0]), float(p[1])


class Occupancy:
    """Cost raster at 1/4 resolution with summed-area lookups (decorations, labels)."""

    def __init__(self, W, H, k=4):
        self.k = k
        self.cost = np.zeros((H // k + 1, W // k + 1))
        self.W, self.H = W, H

    def add_rect(self, box, c):
        k = self.k
        x0, y0, x1, y1 = [int(v / k) for v in box]
        self.cost[max(0, y0):max(0, y1 + 1), max(0, x0):max(0, x1 + 1)] += c

    def add_disc(self, x, y, r, c):
        k = self.k
        Y, X = np.ogrid[0:self.cost.shape[0], 0:self.cost.shape[1]]
        self.cost[((X * k - x) ** 2 + (Y * k - y) ** 2) <= r * r] += c

    def add_mask(self, m, c):
        k = self.k
        small = m[::k, ::k]
        self.cost[:small.shape[0], :small.shape[1]] += small * c

    def add_line(self, pts, w, c):
        img = Image.new("L", self.cost.shape[::-1], 0)
        ImageDraw.Draw(img).line([(x / self.k, y / self.k) for x, y in pts], fill=255, width=max(1, int(w / self.k)))
        self.cost += np.asarray(img, float) / 255.0 * c

    def sat(self):
        return np.pad(self.cost, ((1, 0), (1, 0))).cumsum(0).cumsum(1)

    def box_cost(self, box, S=None):
        S = self.sat() if S is None else S
        k = self.k
        x0, y0, x1, y1 = [int(round(v / k)) for v in box]
        if x0 < 0 or y0 < 0 or x1 >= self.cost.shape[1] or y1 >= self.cost.shape[0]:
            return 1e12
        return S[y1, x1] - S[y0, x1] - S[y1, x0] + S[y0, x0]


def best_place(occ, w, h, candidates, prefer=None):
    """Lowest-cost box of w x h among candidate top-left corners."""
    S = occ.sat()
    best, bc = None, 1e18
    for k, (x, y) in enumerate(candidates):
        c = occ.box_cost((x, y, x + w, y + h), S)
        if prefer is not None:
            c += prefer(x, y)
        if c < bc:
            best, bc = (x, y), c
    return best, bc


# ---------------------------------------------------------------------------------------------
# Terrain raster

def terrain(proj, mapdef, feat, W, H, seed, detail=True):
    """RGB float image of sea and land, the land mask, the lake mask and the relief."""
    land, lake = land_mask = P.land_mask(proj, mapdef, W, H)
    solid = np.clip(land - lake, 0, 1)
    h = P.heightfield(proj, feat, land, W, H, seed)
    col = P.biome_colour(proj, feat, W, H, h, seed)
    px = max(W, H) / 2560.0      # feature sizes below are for the 2560-wide map
    sh = P.shade(h, 3.2 * px)
    # hill shading: lit slopes lighter, shaded slopes darker and cooler
    lit = np.clip(sh, -1, 1)
    flat = 0.58
    k = (lit - flat)
    col = col * (1.0 + 0.5 * np.clip(k, -0.5, 0.45)[..., None])
    col = col + np.array([-6, -2, 10.0])[None, None] * np.clip(-k, 0, 1)[..., None] * 2.0
    # snow above the snow line (noisy edge), rock grey on the steep high slopes
    sn = P.fbm((H, W), seed + 21, octaves=5, base=12)
    snow = P.smoothstep(0.74, 0.86, h + (sn - 0.5) * 0.2)
    rock = P.smoothstep(0.45, 0.7, h) * (1 - snow)
    col = col * (1 - 0.35 * rock[..., None]) + np.array([150, 140, 128.0]) * 0.35 * rock[..., None]
    snow_col = P.SNOW[None, None] * (0.86 + 0.16 * np.clip(sh, 0, 1))[..., None]
    col = col * (1 - snow[..., None]) + snow_col * snow[..., None]
    # paper grain over the land
    grain = P.fbm((H, W), seed + 22, octaves=3, base=80) - 0.5
    col = col * (1.0 + grain[..., None] * 0.08)
    # sea: depth tint by distance to the coast, a glow along the shore, water lines
    dist = ndimage.distance_transform_edt(land < 0.5)
    depth = P.smoothstep(0, 220 * px, dist)
    sea = P.SEA_SHALLOW[None, None] * (1 - depth[..., None]) + P.SEA_DEEP[None, None] * depth[..., None]
    swirl = P.fbm((H, W), seed + 23, octaves=5, base=6) - 0.5
    sea = sea * (1.0 + swirl[..., None] * 0.10)
    glow = np.exp(-dist / (10.0 * px))
    sea = sea * (1 - glow[..., None] * 0.6) + P.SEA_GLOW[None, None] * glow[..., None] * 0.6
    for off, a in ((15, 0.20), (28, 0.13), (44, 0.08)):
        line = np.exp(-((dist - off * px) / max(0.9, 1.3 * px)) ** 2)
        sea = sea * (1 - line[..., None] * a) + np.array([214, 236, 236.0])[None, None] * line[..., None] * a
    # lakes: shallow water with a glow
    ldist = ndimage.distance_transform_edt(lake > 0.5)
    lk = P.SEA_SHALLOW[None, None] * 1.08 + 0 * ldist[..., None]
    out = sea * (1 - land[..., None]) + col * land[..., None]
    out = out * (1 - lake[..., None]) + lk * lake[..., None]
    return np.clip(out, 0, 255), land, lake, h


# ---------------------------------------------------------------------------------------------
# The full map

class MapArt:
    def __init__(self, rm, mapdef, feat, nodes, edges, title, subtitle, W=2560, H=1440, seed=1, log=print,
                 mini=False, k=None):
        self.rm, self.mapdef, self.feat = rm, mapdef, feat
        self.nodes = {n.id: n for n in nodes}
        self.order = nodes
        self.edges = edges
        self.title, self.subtitle = title, subtitle
        self.W, self.H, self.seed, self.log = W, H, seed, log
        self.mini = mini
        self.k = k if k is not None else W / 2560.0    # sizes below are for a 2560-wide canvas

    @staticmethod
    def mini_size(rm, mapdef, nodes, longest=1024, margin=0.035):
        """Canvas of the progress map: the land's box (and the nodes) at `longest` pixels."""
        pr = P.Projection(rm, mapdef, (0, 0, 1000, 1000), [(n.lon, n.lat) for n in nodes])
        a = (pr.by1 - pr.by0) / (pr.bx1 - pr.bx0)
        inner = longest * (1 - 2 * margin)
        w, h = (inner, inner * a) if a <= 1 else (inner / a, inner)
        pad = 2 * margin * longest
        return int(round(w + pad)), int(round(h + pad))

    # -- geometry ------------------------------------------------------------------------------
    def layout(self, margin=120, medal=(44, 52, 46), gap=10):
        W, H, k = self.W, self.H, self.k
        if self.mini:
            B = 0
            m = 0.035 * max(W, H)
            rect = (m, m, W - m, H - m)
        else:
            B = int(30 * k)
            rect = (B + margin * k, B + margin * k * 0.8, W - B - margin * k, H - B - margin * k * 0.8)
        self.border = B
        pts = [(n.lon, n.lat) for n in self.order]
        self.proj = P.Projection(self.rm, self.mapdef, rect, pts)
        r_stage, r_dest, r_start = (v * k for v in medal)
        for n in self.order:
            n.ax, n.ay = self.proj(n.lon, n.lat)
            n.x, n.y = n.ax, n.ay
            n.r = 0.0 if self.mini else (r_dest if n.kind == "dest" else (r_start if n.kind == "start" else r_stage))
        if not self.mini:
            relax(self.order, (B + 8, B + 8, W - B - 8, H - B - 8), gap=gap * k)
        self.curves = {}
        for a, b in self.edges:
            na, nb = self.nodes[a], self.nodes[b]
            bend = 0.08 if b.split("-")[-1] == "1" else -0.05
            self.curves[(a, b)] = P.curve((na.x, na.y), (nb.x, nb.y), bend, n=48)

    # -- painting ------------------------------------------------------------------------------
    def paint(self, medallions):
        W, H, k = self.W, self.H, self.k
        log = self.log
        log("    terrain %dx%d" % (W, H))
        base, land, lake, hgt = terrain(self.proj, self.mapdef, self.feat, W, H, self.seed)
        self.land = land
        img = Image.fromarray(base.astype(np.uint8), "RGB").convert("RGBA")
        S = 2
        layer = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        rng = np.random.default_rng(self.seed)
        sp = lambda p: (p[0] * S, p[1] * S)
        # graticule (sea only, faint)
        (g_lon0, g_lon1), (g_lat0, g_lat1) = self.mapdef["grid"]
        grat = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grat)
        step = 10 if (g_lon1 - g_lon0) > 60 else 5
        for lon in range(int(math.floor(g_lon0 / step) * step) - 20, g_lon1 + 21, step):
            gd.line([sp(self.proj(lon, la)) for la in np.linspace(g_lat0 - 25, g_lat1 + 25, 30)],
                    fill=(220, 236, 240, 46), width=int(2 * k * S))
        for lat in range(int(math.floor(g_lat0 / step) * step) - 20, g_lat1 + 21, step):
            gd.line([sp(self.proj(lo, lat)) for lo in np.linspace(g_lon0 - 30, g_lon1 + 30, 40)],
                    fill=(220, 236, 240, 46), width=int(2 * k * S))
        sea_mask = Image.fromarray(((1 - land) * 255).astype(np.uint8)).resize((W * S, H * S))
        ga = np.asarray(grat).copy()
        ga[..., 3] = (ga[..., 3].astype(float) * np.asarray(sea_mask) / 255.0).astype(np.uint8)
        layer = Image.alpha_composite(layer, Image.fromarray(ga, "RGBA"))
        d = ImageDraw.Draw(layer)
        # rivers
        for line, width in self.feat["rivers"]:
            pts = meander_pts(self.proj, line, rng, k)
            P.poly_width_line(d, [sp(p) for p in pts], 1.0 * k * S, width * k * S, P.RIVER + (255,))
        # coast line
        for land_poly in self.mapdef["lands"]:
            pts = [sp(self.proj(*p)) for p in land_poly]
            d.line(pts + [pts[0]], fill=P.COAST_LINE + (220,), width=int(3 * k * S), joint="curve")
        for lake_poly in self.mapdef["lakes"]:
            pts = [sp(self.proj(*p)) for p in lake_poly]
            d.line(pts + [pts[0]], fill=(60, 96, 120, 200), width=int(2 * k * S), joint="curve")
        # glyphs: trees, dunes, peaks (back to front)
        log("    glyphs")
        glyphs = self.glyphs(hgt, land, lake, rng)
        for g in sorted(glyphs, key=lambda g: g[2]):
            kind, x, y, size, extra = g
            if kind == "peak":
                P.mountain_glyph(d, x * S, y * S, size * S, extra, rng)
            elif kind == "dune":
                P.dune_glyph(d, x * S, y * S, size * S)
            else:
                P.tree_glyph(d, x * S, y * S, size * S, kind, rng)
        # sea names
        self.sea_boxes = []
        for lon, lat, name, size, ang in ([] if self.mini else self.feat["seas"]):
            x, y = self.proj(lon, lat)
            if not (60 * k < x < W - 60 * k and 60 * k < y < H - 60 * k):
                continue
            f = P.font("italic", 34 * k * size * S)
            t = Image.new("RGBA", (int(d.textlength(name, font=f) + 40), int(60 * k * size * S + 20)), (0, 0, 0, 0))
            ImageDraw.Draw(t).text((t.size[0] / 2, t.size[1] / 2), "  ".join(name) if name.isupper() else name, font=f,
                                   fill=(200, 226, 232, 150), anchor="mm")
            if name.isupper():
                t = Image.new("RGBA", (int(d.textlength("  ".join(name), font=f) + 40), t.size[1]), (0, 0, 0, 0))
                ImageDraw.Draw(t).text((t.size[0] / 2, t.size[1] / 2), "  ".join(name), font=f, fill=(200, 226, 232, 150),
                                       anchor="mm")
            t = t.rotate(ang, expand=True, resample=Image.BICUBIC)
            m0 = (self.border + 24 * k) * S
            tx = int(min(max(x * S - t.size[0] / 2, m0), W * S - m0 - t.size[0]))
            ty = int(min(max(y * S - t.size[1] / 2, m0), H * S - m0 - t.size[1]))
            layer.alpha_composite(t, (tx, ty))
            self.sea_boxes.append((tx / S, ty / S, (tx + t.size[0]) / S, (ty + t.size[1]) / S))
        d = ImageDraw.Draw(layer)
        # roads: every leg, an outlined cream road with a dashed centre
        for (a, b), pts in self.curves.items():
            na, nb = self.nodes[a], self.nodes[b]
            q = P.trim(pts, na.r * 0.6, nb.r * 0.6)
            qs = [sp(p) for p in q]
            d.line(qs, fill=P.ROAD_EDGE + (255,), width=int(11 * k * S), joint="curve")
            d.line(qs, fill=P.ROAD_FILL + (255,), width=int(6 * k * S), joint="curve")
            dash_line(d, qs, 9 * k * S, 9 * k * S, (176, 146, 110, 255), max(1, int(2 * k * S)))
        layer = layer.resize((W, H), Image.LANCZOS)
        img = Image.alpha_composite(img, layer)
        if self.mini:
            return img
        # pins and leader lines where a medallion moved off its place
        lead = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lead)
        for n in self.order:
            if math.hypot(n.x - n.ax, n.y - n.ay) > n.r * 0.55:
                dash_line(ld, [sp((n.ax, n.ay)), sp((n.x, n.y))], 6 * k * S, 5 * k * S, P.INK + (230,), int(2.4 * k * S))
                r = 5.5 * k * S
                ld.ellipse((n.ax * S - r, n.ay * S - r, n.ax * S + r, n.ay * S + r), fill=P.RED + (255,),
                           outline=P.INK + (255,), width=int(1.6 * k * S))
        img = Image.alpha_composite(img, lead.resize((W, H), Image.LANCZOS))
        # medallions
        for n in self.order:
            m = medallions[n.id]
            img.alpha_composite(m, (int(round(n.x - m.size[0] / 2)), int(round(n.y - m.size[1] / 2))))
        # decorations and labels (2x layer)
        top = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        self.decorate(top, S)
        img = Image.alpha_composite(img, top.resize((W, H), Image.LANCZOS))
        return img

    def glyphs(self, hgt, land, lake, rng):
        """Illustrated symbols: peaks along the high ground, trees in forests, dunes in deserts;
        none under the medallions or the roads."""
        W, H, k = self.W, self.H, self.k
        block = np.zeros((H, W), bool)
        blk = Image.new("L", (W, H), 0)
        bd = ImageDraw.Draw(blk)
        for n in self.order:
            r = n.r * 1.25
            bd.ellipse((n.x - r, n.y - r * 1.3, n.x + r, n.y + r), fill=255)
        for pts in self.curves.values():
            bd.line(pts, fill=255, width=int(26 * k))
        block = np.asarray(blk) > 0
        solid = (land > 0.9) & (lake < 0.1)
        coast = ndimage.distance_transform_edt(solid)
        out = []
        # peaks: local maxima of the relief on a jittered grid
        step = int(44 * k) if not self.mini else int(60 * k)
        for y in range(step, H - step, step):
            for x in range(step, W - step, step):
                jx = int(x + rng.uniform(-0.45, 0.45) * step)
                jy = int(y + rng.uniform(-0.45, 0.45) * step)
                hv = hgt[jy, jx]
                if hv < 0.42 or coast[jy, jx] < 10 * k or block[jy, jx]:
                    continue
                if rng.random() > min(1.0, (hv - 0.38) * 1.8):
                    continue
                size = (20 + 26 * min(1.0, (hv - 0.42) / 0.55)) * k * (0.6 if self.mini else 1.0)
                out.append(("peak", jx, jy + size * 0.35, size, hv > 0.62))
        # trees and dunes by biome colour class (sampled from the biome blobs)
        ys, xs = np.mgrid[int(20 * k):H - int(20 * k):int(22 * k), int(20 * k):W - int(20 * k):int(22 * k)]
        lon, lat = self.proj.inverse(xs.astype(float), ys.astype(float))
        coslat = math.cos(math.radians(self.rm.LAT0))
        best = np.full(xs.shape, "", dtype=object)
        bw = np.full(xs.shape, 0.3)
        for blon, blat, r, b in self.feat["biomes"]:
            w = np.exp(-(((lon - blon) * coslat) ** 2 + (lat - blat) ** 2) / (r * r) * 0.9)
            sel = w > bw
            best[sel] = b
            bw = np.maximum(bw, w)
        for (yy, xx), b in np.ndenumerate(best):
            x, y = xs[yy, xx] + rng.uniform(-8, 8) * k, ys[yy, xx] + rng.uniform(-8, 8) * k
            xi, yi = int(x), int(y)
            if not (0 <= xi < W and 0 <= yi < H) or block[yi, xi] or coast[yi, xi] < 8 * k or hgt[yi, xi] > 0.4:
                continue
            if self.mini:
                continue
            if b in ("boreal", "forest") and rng.random() < 0.5:
                for _ in range(rng.integers(2, 4)):
                    out.append(("conifer", x + rng.uniform(-9, 9) * k, y + rng.uniform(-5, 5) * k, 15 * k, None))
            elif b in ("deciduous", "jungle") and rng.random() < 0.45:
                for _ in range(rng.integers(2, 4)):
                    out.append(("broad" if b == "deciduous" else "palmy", x + rng.uniform(-9, 9) * k,
                                y + rng.uniform(-5, 5) * k, 14 * k, None))
            elif b == "dunes" and rng.random() < 0.5:
                out.append(("dune", x, y, 11 * k, None))
        return [(g[0], g[1], g[2], g[3], g[4]) for g in out]

    # -- decorations ---------------------------------------------------------------------------
    def occupancy(self):
        occ = Occupancy(self.W, self.H)
        occ.add_mask(self.land, 1.0)
        for n in self.order:
            occ.add_disc(n.x, n.y, n.r * 1.3, 60.0)
        for pts in self.curves.values():
            occ.add_line(pts, 30 * self.k, 6.0)
        for b in getattr(self, "sea_boxes", []):
            occ.add_rect(b, 30.0)
        return occ

    def decorate(self, layer, S):
        W, H, k = self.W, self.H, self.k
        B = self.border
        occ = self.occupancy()
        m = B + 10 * k          # the frame: nothing placed on it
        for box in ((0, 0, W, m), (0, H - m, W, H), (0, 0, m, H), (W - m, 0, W, H)):
            occ.add_rect(box, 1e6)
        d = ImageDraw.Draw(layer)
        inner = (B + 12 * k, B + 12 * k, W - B - 12 * k, H - B - 12 * k)

        def corners(w, h, step=24):
            out = []
            for y in np.arange(inner[1], inner[3] - h, step * k):
                for x in np.arange(inner[0], inner[2] - w, step * k):
                    out.append((float(x), float(y)))
            return out

        def edge_pref(x, y, w, h):
            # prefer boxes near an edge or a corner of the frame
            dx = min(x - inner[0], inner[2] - (x + w))
            dy = min(y - inner[1], inner[3] - (y + h))
            return (min(dx, 400 * k) + min(dy, 400 * k)) * 4.0
        # title cartouche
        f_t = P.font("title", 64 * k)
        f_s = P.font("italic", 27 * k)
        tw = max(d.textlength(self.title.upper(), font=P.font("title", 64 * k * S)) / S,
                 d.textlength(self.subtitle, font=P.font("italic", 27 * k * S)) / S)
        cw, ch = tw + 120 * k, 168 * k
        pos, _ = best_place(occ, cw, ch, corners(cw, ch), lambda x, y: edge_pref(x, y, cw, ch))
        self.cartouche = (pos[0], pos[1], pos[0] + cw, pos[1] + ch)
        occ.add_rect(self.cartouche, 1e6)
        draw_cartouche(layer, self.cartouche, self.title.upper(), self.subtitle, S, k)
        # legend
        lw, lh = 330 * k, 318 * k
        pos, _ = best_place(occ, lw, lh, corners(lw, lh), lambda x, y: edge_pref(x, y, lw, lh))
        self.legend = (pos[0], pos[1], pos[0] + lw, pos[1] + lh)
        occ.add_rect(self.legend, 1e6)
        draw_legend(layer, self.legend, S, k)
        # compass
        cs = 190 * k
        pos, _ = best_place(occ, cs, cs, corners(cs, cs), lambda x, y: edge_pref(x, y, cs, cs) * 0.5)
        self.compass = (pos[0], pos[1], pos[0] + cs, pos[1] + cs)
        occ.add_rect(self.compass, 1e6)
        comp = P.compass(cs * S)
        layer.alpha_composite(comp, (int(pos[0] * S), int(pos[1] * S)))
        # scale bar
        sw, sh = 360 * k, 74 * k
        pos, _ = best_place(occ, sw, sh, corners(sw, sh), lambda x, y: edge_pref(x, y, sw, sh))
        self.scale = (pos[0], pos[1], pos[0] + sw, pos[1] + sh)
        occ.add_rect(self.scale, 1e6)
        draw_scale(layer, self.scale, self.proj, self.rm, S, k)
        # labels of the nodes, then the frame
        self.place_labels(layer, occ, S)
        draw_frame(layer, W, H, B, self.proj, self.mapdef, S, k)

    def place_labels(self, layer, occ, S):
        k = self.k
        d = ImageDraw.Draw(layer)
        self.labels = {}
        order = sorted(self.order, key=lambda n: {"start": 0, "dest": 1}.get(n.kind, 2))
        for n in order:
            if n.kind == "dest":
                f1, f2 = P.font("title", 33 * k * S), P.font("plain", 23 * k * S)
                t1, t2 = n.label.upper(), n.region
                w = max(d.textlength(t1, font=f1), d.textlength(t2, font=f2)) / S + 34 * k
                h = 84 * k
            elif n.kind == "start":
                f1, f2 = P.font("title", 28 * k * S), P.font("plain", 20 * k * S)
                t1, t2 = n.label.upper(), "START"
                w = max(d.textlength(t1, font=f1), d.textlength(t2, font=f2)) / S + 34 * k
                h = 74 * k
            else:
                f1 = P.font("label", 28 * k * S)
                t1, t2, f2 = n.label, None, None
                w = d.textlength(t1, font=f1) / S + 30 * k + 32 * k   # ribbon tails
                h = 42 * k
            gap = 6 * k
            cands = [
                (n.x - w / 2, n.y + n.r + gap), (n.x - w / 2, n.y - n.r * 1.22 - gap - h),
                (n.x + n.r + gap, n.y - h / 2), (n.x - n.r - gap - w, n.y - h / 2),
                (n.x + n.r * 0.7, n.y + n.r * 0.7), (n.x - n.r * 0.7 - w, n.y + n.r * 0.7),
                (n.x + n.r * 0.7, n.y - n.r * 0.8 - h), (n.x - n.r * 0.7 - w, n.y - n.r * 0.8 - h),
                (n.x - w / 2, n.y + n.r + gap + h * 0.9), (n.x - w / 2, n.y - n.r * 1.22 - gap - h * 1.9),
            ]
            S_ = occ.sat()
            best, bc = None, 1e18
            for i, (x, y) in enumerate(cands):
                c = occ.box_cost((x, y, x + w, y + h), S_) + i * 30.0
                if c < bc:
                    best, bc = (x, y), c
            x, y = best
            box = (x, y, x + w, y + h)
            occ.add_rect(box, 5e4)
            self.labels[n.id] = box
            if n.kind in ("dest", "start"):
                col = P.RED if n.kind == "dest" else P.GOLD
                sbox = tuple(v * S for v in box)
                sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
                ImageDraw.Draw(sh).rounded_rectangle(tuple(v + 6 * k * S for v in sbox), radius=10 * k * S, fill=(0, 0, 0, 90))
                layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5 * k * S)))
                d = ImageDraw.Draw(layer)
                d.rounded_rectangle(sbox, radius=10 * k * S, fill=P.NAVY + (240,), outline=col + (255,), width=int(3 * k * S))
                d.text(((x + w / 2) * S, (y + h * 0.38) * S), t1, font=f1, fill=(255, 244, 222), anchor="mm")
                d.text(((x + w / 2) * S, (y + h * 0.76) * S), t2, font=f2, fill=(196, 208, 226), anchor="mm")
            else:
                P.ribbon(d, (x + w / 2) * S, y * S, t1, f1, anchor="mt", pad=10 * k * S)


def meander_pts(proj, line, rng, k):
    pts = [proj(*p) for p in line]
    return P.meander(pts, rng, amp=2.6 * k, step=7 * k)


def dash_line(d, pts, on, off, fill, width):
    acc, draw = 0.0, True
    seg_pts = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        t = 0.0
        while t < L:
            left = (on if draw else off) - acc
            step = min(left, L - t)
            t2 = t + step
            p = (a[0] + (b[0] - a[0]) * t2 / max(L, 1e-9), a[1] + (b[1] - a[1]) * t2 / max(L, 1e-9))
            if draw:
                seg_pts.append(p)
            acc += step
            t = t2
            if acc >= (on if draw else off) - 1e-9:
                if draw and len(seg_pts) > 1:
                    d.line(seg_pts, fill=fill, width=width)
                draw = not draw
                acc = 0.0
                seg_pts = [p]
    if draw and len(seg_pts) > 1:
        d.line(seg_pts, fill=fill, width=width)


def draw_cartouche(layer, box, title, subtitle, S, k):
    x0, y0, x1, y1 = (v * S for v in box)
    sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x0 + 10 * k * S, y0 + 12 * k * S, x1 + 10 * k * S, y1 + 12 * k * S),
                                         radius=22 * k * S, fill=(0, 0, 0, 110))
    layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9 * k * S)))
    d = ImageDraw.Draw(layer)
    # scroll ends
    rr = (y1 - y0) * 0.5
    for cx in (x0 + rr * 0.35, x1 - rr * 0.35):
        d.ellipse((cx - rr * 0.36, y0 + rr * 0.1, cx + rr * 0.36, y1 - rr * 0.1), fill=P.PAPER_DARK + (255,),
                  outline=P.INK + (255,), width=int(3 * k * S))
    d.rounded_rectangle((x0 + rr * 0.35, y0, x1 - rr * 0.35, y1), radius=10 * k * S, fill=P.PAPER + (255,),
                        outline=P.INK + (255,), width=int(4 * k * S))
    m = 12 * k * S
    d.rounded_rectangle((x0 + rr * 0.35 + m, y0 + m, x1 - rr * 0.35 - m, y1 - m), radius=6 * k * S,
                        outline=P.GOLD_DARK + (255,), width=int(2 * k * S))
    cx = (x0 + x1) / 2
    d.text((cx, y0 + (y1 - y0) * 0.42), title, font=P.font("title", 64 * k * S), fill=P.INK + (255,), anchor="mm")
    d.text((cx, y0 + (y1 - y0) * 0.76), subtitle, font=P.font("italic", 27 * k * S), fill=(96, 70, 48, 255), anchor="mm")
    # small ornaments by the title
    for sgn in (-1, 1):
        ox = cx + sgn * (d.textlength(title, font=P.font("title", 64 * k * S)) / 2 + 26 * k * S)
        oy = y0 + (y1 - y0) * 0.42
        r = 8 * k * S
        d.polygon([(ox - r, oy), (ox, oy - r), (ox + r, oy), (ox, oy + r)], fill=P.RED + (255,), outline=P.INK + (255,))


def draw_legend(layer, box, S, k):
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(layer)
    sb = tuple(v * S for v in box)
    d.rounded_rectangle(sb, radius=14 * k * S, fill=P.PAPER + (236,), outline=P.INK + (255,), width=int(3 * k * S))
    d.text(((x0 + x1) / 2 * S, (y0 + 30 * k) * S), "LEGEND", font=P.font("title", 26 * k * S), fill=P.INK + (255,),
           anchor="mm")
    f = P.font("plain", 21 * k * S)
    rows = ["start", "stage", "dest", "road", "route", "peak", "river"]
    names = {"start": "Start", "stage": "Stage and its landmark", "dest": "Destination", "road": "Road of a leg",
             "route": "Your route", "peak": "Mountains", "river": "River and lake"}
    rng = np.random.default_rng(3)
    for i, r in enumerate(rows):
        cy = (y0 + 70 * k + i * 38 * k) * S
        cx = (x0 + 44 * k) * S
        u = 13 * k * S
        if r == "start":
            star = [(cx + (u if q % 2 == 0 else u * 0.45) * math.cos(math.radians(-90 + 36 * q)),
                     cy + (u if q % 2 == 0 else u * 0.45) * math.sin(math.radians(-90 + 36 * q))) for q in range(10)]
            d.polygon(star, fill=(255, 206, 70, 255), outline=P.INK + (255,))
        elif r in ("stage", "dest"):
            d.ellipse((cx - u, cy - u, cx + u, cy + u), fill=(P.GOLD if r == "stage" else P.GOLD) + (255,),
                      outline=P.INK + (255,), width=int(2 * k * S))
            d.ellipse((cx - u * 0.62, cy - u * 0.62, cx + u * 0.62, cy + u * 0.62),
                      fill=((170, 210, 230) if r == "stage" else P.RED) + (255,))
        elif r == "road":
            d.line([(cx - 2 * u, cy), (cx + 2 * u, cy)], fill=P.ROAD_EDGE + (255,), width=int(11 * k * S))
            d.line([(cx - 2 * u, cy), (cx + 2 * u, cy)], fill=P.ROAD_FILL + (255,), width=int(6 * k * S))
        elif r == "route":
            d.line([(cx - 2 * u, cy), (cx + 2 * u, cy)], fill=(255, 250, 240, 255), width=int(13 * k * S))
            d.line([(cx - 2 * u, cy), (cx + 2 * u, cy)], fill=P.RED + (255,), width=int(8 * k * S))
        elif r == "peak":
            P.mountain_glyph(d, cx, cy + u * 0.8, u * 2.2, True, rng)
        else:
            P.poly_width_line(d, [(cx - 2 * u, cy + u * 0.3), (cx - u, cy - u * 0.2), (cx, cy + u * 0.2),
                                  (cx + u * 0.6, cy)], 1.5 * k * S, 5 * k * S, P.RIVER + (255,))
            d.ellipse((cx + u * 0.6, cy - u * 0.5, cx + u * 2.0, cy + u * 0.5), fill=tuple(int(v * 1.08) for v in P.SEA_SHALLOW) + (255,),
                      outline=(60, 96, 120, 255))
        d.text(((x0 + 84 * k) * S, cy), names[r], font=f, fill=P.INK + (255,), anchor="lm")


def draw_scale(layer, box, proj, rm, S, k):
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(layer)
    cy_lat = proj.inverse(np.array([(x0 + x1) / 2]), np.array([(y0 + y1) / 2]))[1][0]
    cy_lat = float(np.clip(cy_lat, -60, 70))
    km_per_px = 111.2 / proj.px_per_deg_lat(cy_lat)
    target = (x1 - x0 - 50 * k) * km_per_px
    nice = [50, 100, 200, 250, 500, 1000, 2000]
    L = max([v for v in nice if v <= target] or [nice[0]])
    px = L / km_per_px
    sb = tuple(v * S for v in box)
    d.rounded_rectangle(sb, radius=10 * k * S, fill=P.PAPER + (230,), outline=P.INK + (255,), width=int(2 * k * S))
    bx0 = x0 + (x1 - x0 - px) / 2
    by = y0 + 30 * k
    n = 4
    for i in range(n):
        a = bx0 + px * i / n
        b = bx0 + px * (i + 1) / n
        d.rectangle((a * S, by * S, b * S, (by + 12 * k) * S), fill=(P.INK if i % 2 == 0 else P.PAPER) + (255,),
                    outline=P.INK + (255,), width=int(2 * k * S))
    f = P.font("plain", 19 * k * S)
    d.text((bx0 * S, (by - 5 * k) * S), "0", font=f, fill=P.INK + (255,), anchor="mb")
    d.text(((bx0 + px / 2) * S, (by - 5 * k) * S), "%d" % (L // 2), font=f, fill=P.INK + (255,), anchor="mb")
    d.text(((bx0 + px) * S, (by - 5 * k) * S), "%d km" % L, font=f, fill=P.INK + (255,), anchor="mb")
    d.text((((x0 + x1) / 2) * S, (by + 30 * k) * S), "scale at %d° %s" % (abs(round(cy_lat)), "N" if cy_lat >= 0 else "S"),
           font=P.font("italic", 17 * k * S), fill=(96, 70, 48, 255), anchor="mm")


def draw_frame(layer, W, H, B, proj, mapdef, S, k):
    d = ImageDraw.Draw(layer)
    # outer parchment band with alternating degree ticks
    band = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    bd.rectangle((0, 0, W * S, H * S), fill=P.PAPER + (255,))
    bd.rectangle((B * S, B * S, (W - B) * S, (H - B) * S), fill=(0, 0, 0, 0))
    layer.alpha_composite(band)
    d = ImageDraw.Draw(layer)
    t = B * 0.32
    d.rectangle((t * S, t * S, (W - t) * S, (H - t) * S), outline=P.INK + (255,), width=int(2 * k * S))
    d.rectangle(((B - 2 * k) * S, (B - 2 * k) * S, (W - B + 2 * k) * S, (H - B + 2 * k) * S), outline=P.INK + (255,),
                width=int(3 * k * S))
    # chequered degree bar along the inner edge (every 5 degrees)
    (g_lon0, g_lon1), (g_lat0, g_lat1) = mapdef["grid"]
    bar0, bar1 = B * 0.5, B * 0.82
    lons = [proj(lo, 0.5 * (g_lat0 + g_lat1))[0] for lo in range(g_lon0 - 40, g_lon1 + 41, 5)]
    xs = sorted(x for x in lons if B < x < W - B)
    for i in range(len(xs) - 1):
        if i % 2 == 0:
            for yb in ((bar0, bar1), (H - bar1, H - bar0)):
                d.rectangle((xs[i] * S, yb[0] * S, xs[i + 1] * S, yb[1] * S), fill=P.INK + (255,))
    lats = [proj(0.5 * (g_lon0 + g_lon1), la)[1] for la in range(g_lat0 - 40, g_lat1 + 41, 5)]
    ys = sorted(y for y in lats if B < y < H - B)
    for i in range(len(ys) - 1):
        if i % 2 == 0:
            for xb in ((bar0, bar1), (W - bar1, W - bar0)):
                d.rectangle((xb[0] * S, ys[i] * S, xb[1] * S, ys[i + 1] * S), fill=P.INK + (255,))
    for (x, y) in ((B * 0.5, B * 0.5), (W - B * 0.5, B * 0.5), (B * 0.5, H - B * 0.5), (W - B * 0.5, H - B * 0.5)):
        r = B * 0.42
        d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=P.GOLD + (255,), outline=P.INK + (255,),
                  width=int(2 * k * S))
