r"""Route map of a course: our own stylised map (outlines drawn by hand from a few dozen
coastline and border points, simplified; no map data used: tools/route_map_outlines.py, the
USA for coast to coast, Africa, Europe, Asia, South America for the world routes, chosen by the
route JSON's "map": {"outline": ..., "heading": "east" | "south" | "north"}), the stage nodes,
every leg as a line and, optionally, a route driven highlighted. Writes the art as PNG and the
same map as data for the engine's overlay (src/RouteMap.*). `world` draws the selection map of
the five world routes (src/RouteSelect.*).

    tools\.venv\Scripts\python tools\route_map.py [route] [--out DIR] [--route-driven 1-1,2-1,3-2,...]

Outputs (DIR, default work\agent_coast\legs):
    route_map.png          the map at 1600 x 1000
    route_map_<legs>.png   with a route highlighted (--route-driven)
    route_map.txt          engine data: projected outline triangles and edges, lakes, nodes
The leg names, regions and destinations come from the route JSON (our own names).
"""

import argparse
import json
import math
import os
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)

import route_map_outlines as outlines  # noqa: E402

OUTLINE, LAKES = outlines.USA_OUTLINE, outlines.USA_LAKES
LAT0, LON0 = 38.0, -96.0
MAP = outlines.MAPS["usa"]     # the map being drawn (use_map)


def use_map(spec):
    """Selects the outline of a route ("map": {"outline": name}; default the USA)."""
    global MAP, LAT0, LON0
    MAP = outlines.MAPS[spec.get("map", {}).get("outline", "usa")]
    LAT0, LON0 = MAP["lat0"], MAP["lon0"]
    return MAP


def project(lon, lat):
    """Equirectangular, x scaled by cos(lat0): (x, y) with y down, in degrees. A map with a
    "lat_warp" ((latitudes), (drawn latitudes)) stretches some latitudes (Europe: Italy and the
    Alps, where four of the five stages lie, drawn larger than Scandinavia)."""
    w = MAP.get("lat_warp")
    if w:
        lat = _interp(lat, w[0], w[1])
        lat0 = _interp(LAT0, w[0], w[1])
    else:
        lat0 = LAT0
    return ((lon - LON0) * math.cos(math.radians(LAT0)), -(lat - lat0))


def _interp(v, xs, ys):
    if v <= xs[0]:
        return ys[0] + (v - xs[0]) * (ys[1] - ys[0]) / (xs[1] - xs[0])
    for k in range(1, len(xs)):
        if v <= xs[k]:
            return ys[k - 1] + (v - xs[k - 1]) * (ys[k] - ys[k - 1]) / (xs[k] - xs[k - 1])
    return ys[-1] + (v - xs[-1]) * (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])


def children(lid):
    k, i = (int(v) for v in lid.split("-"))
    return "%d-%d" % (k + 1, i), "%d-%d" % (k + 1, i + 1)


def edges(spec):
    """(from node id or "start", to leg id) for every way a leg can be driven."""
    ids = {l["id"] for l in spec["legs"]}
    out = [("start", "1-1")]
    for l in spec["legs"]:
        for c in children(l["id"]):
            if c in ids:
                out.append((l["id"], c))
    return out


class Frame:
    def __init__(self, w, h, margin=70, top=0):
        """top: extra room above the map (the title band of the world routes' maps)."""
        pts = [project(*p) for land in MAP["lands"] for p in land]
        self.x0, self.x1 = min(p[0] for p in pts), max(p[0] for p in pts)
        self.y0, self.y1 = min(p[1] for p in pts), max(p[1] for p in pts)
        self.s = min((w - 2 * margin) / (self.x1 - self.x0), (h - 2 * margin - top) / (self.y1 - self.y0))
        self.ox = (w - (self.x1 - self.x0) * self.s) / 2
        self.oy = top + (h - top - (self.y1 - self.y0) * self.s) / 2

    def __call__(self, lon, lat):
        x, y = project(lon, lat)
        return (self.ox + (x - self.x0) * self.s, self.oy + (y - self.y0) * self.s)


def curve(a, b, bend=0.12, n=24):
    """Quadratic curve from a to b, bulging sideways by `bend` of the length."""
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    dx, dy = b[0] - a[0], b[1] - a[1]
    c = (mx - dy * bend, my + dx * bend)
    return [((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0],
             (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]) for t in (k / n for k in range(n + 1))]


def _font(size, bold=True):
    from PIL import ImageFont
    for name in (("arialbd.ttf", "segoeuib.ttf") if bold else ("arial.ttf", "segoeui.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_map(spec, png, route=None, w=1600, h=1000):
    from PIL import Image, ImageDraw, ImageFilter
    use_map(spec)
    S = 2  # supersampling
    W, H = w * S, h * S
    F = Frame(W, H, margin=80 * S, top=MAP.get("title_band", 0) * S)
    img = Image.new("RGB", (W, H), (14, 22, 44))
    d = ImageDraw.Draw(img)
    # Ocean: faint latitude / longitude grid.
    (g_lon0, g_lon1), (g_lat0, g_lat1) = MAP["grid"]
    for lon in range(g_lon0, g_lon1, 5):
        d.line([F(lon, g_lat0 - 2), F(lon, g_lat1 - 1)], fill=(24, 36, 66), width=S)
    for lat in range(g_lat0, g_lat1, 5):
        d.line([F(g_lon0 + 2, lat), F(g_lon1 - 4, lat)], fill=(24, 36, 66), width=S)
    # Land: soft shadow, fill, coastline.
    lands = [[F(*p) for p in poly] for poly in MAP["lands"]]
    shadow = Image.new("L", (W, H), 0)
    for land in lands:
        ImageDraw.Draw(shadow).polygon([(x + 10 * S, y + 12 * S) for x, y in land], fill=150)
    shadow = shadow.filter(ImageFilter.GaussianBlur(9 * S))
    img.paste((4, 8, 18), (0, 0), shadow)
    d = ImageDraw.Draw(img)
    for land in lands:
        d.polygon(land, fill=(226, 206, 160))
    # Stage bands: alternating tint between the stage boundaries (by the nodes' longitudes, or
    # latitudes on a route driven north or south).
    legs = {l["id"]: l for l in spec["legs"]}
    axis = 1 if spec.get("map", {}).get("heading", "east") in ("north", "south") else 0
    stage_pos = {}
    for l in spec["legs"]:
        k = int(l["id"].split("-")[0])
        stage_pos.setdefault(k, []).append(F(*l["map"])[axis])
    bounds = [F(*spec["start"]["map"])[axis]] + [sum(v) / len(v) for k, v in sorted(stage_pos.items())]
    band = Image.new("L", (W, H), 0)
    bd = ImageDraw.Draw(band)
    for k in range(1, len(bounds), 2):
        a0, a1 = sorted((bounds[k - 1], bounds[k]))
        bd.rectangle((a0, 0, a1, H) if axis == 0 else (0, a0, W, a1), fill=34)
    mask = Image.new("L", (W, H), 0)
    for land in lands:
        ImageDraw.Draw(mask).polygon(land, fill=255)
    from PIL import ImageChops
    band = ImageChops.multiply(band, mask)
    img.paste((150, 120, 80), (0, 0), band)
    d = ImageDraw.Draw(img)
    for lake in MAP["lakes"]:
        d.polygon([F(*p) for p in lake], fill=(52, 92, 150))
    for land in lands:
        d.line(land + [land[0]], fill=(248, 236, 206), width=3 * S)

    # Legs as curves between the nodes.
    node = {"start": F(*spec["start"]["map"])}
    for l in spec["legs"]:
        node[l["id"]] = F(*l["map"])
    driven = set()
    if route:
        prev = "start"
        for lid in route:
            driven.add((prev, lid))
            prev = lid
    for a, b in edges(spec):
        pts = curve(node[a], node[b], 0.08 if b.split("-")[1] in ("1",) else -0.05)
        on = (a, b) in driven
        if on:
            d.line(pts, fill=(255, 250, 235), width=13 * S, joint="curve")
            d.line(pts, fill=(222, 60, 40), width=8 * S, joint="curve")
        else:
            d.line(pts, fill=(96, 84, 70), width=5 * S, joint="curve")
            d.line(pts, fill=(170, 150, 120), width=2 * S, joint="curve")
    # Nodes and labels.
    compact = MAP.get("compact", False)     # dense maps: smaller names, no stage plates
    f_name, f_small, f_dest = _font((15 if compact else 19) * S), _font(14 * S, bold=False), _font((20 if compact else 23) * S)
    placed = []   # destination label boxes drawn so far
    for lid, l in legs.items():
        x, y = node[lid]
        k = int(lid.split("-")[0])
        leaf = not any(c in legs for c in children(lid))
        on = route and lid in route
        r = (13 if leaf else 9) * S
        d.ellipse((x - r - 3 * S, y - r - 3 * S, x + r + 3 * S, y + r + 3 * S), fill=(255, 250, 235))
        d.ellipse((x - r, y - r, x + r, y + r), fill=(222, 60, 40) if on else ((40, 70, 120) if leaf else (60, 60, 60)))
        if leaf:
            txt = l.get("finish", {}).get("text", l["name"]).upper()
            tw = max(d.textlength(txt, font=f_dest), d.textlength(l.get("region", ""), font=f_small))
            tx = x + 24 * S
            if tx + tw > W - 10 * S:
                tx = x - 24 * S - tw
            ty = y
            if MAP is not outlines.MAPS["usa"]:
                # World routes: the first free place of right, left, below, above (destinations
                # close together on a north-south route).
                for cx, cy in ((x + 24 * S, y), (x - 24 * S - tw, y), (x - tw / 2, y + 40 * S), (x - tw / 2, y - 62 * S),
                               (x + 24 * S, y + 50 * S), (x - 24 * S - tw, y + 50 * S)):
                    box = (cx - 8 * S, cy - 17 * S, cx + tw + 8 * S, cy + 36 * S)
                    if box[0] < 10 * S or box[2] > W - 10 * S or any(
                            not (box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3]) for b in placed):
                        continue
                    tx, ty = cx, cy
                    break
                placed.append((tx - 8 * S, ty - 17 * S, tx + tw + 8 * S, ty + 36 * S))
            d.rounded_rectangle((tx - 8 * S, ty - 17 * S, tx + tw + 8 * S, ty + 36 * S), radius=7 * S,
                                fill=(14, 22, 44), outline=(222, 60, 40) if on else (90, 110, 150), width=2 * S)
            d.text((tx, ty), txt, font=f_dest, fill=(255, 245, 225), anchor="lm")
            d.text((tx, ty + 24 * S), l.get("region", ""), font=f_small, fill=(190, 205, 230), anchor="lm")
        else:
            # Name and stage on small plates of the land's colour: the legs' lines pass under
            # the text instead of through it.
            txt = l["name"]
            # Compact maps: names of neighbouring legs of a stage alternately above and below.
            below = compact and int(lid.split("-")[1]) % 2 == 0
            ny, nanchor = (y + 14 * S, "mt") if below else (y - 22 * S, "mb")
            plates = [((x, ny), txt, f_name, nanchor)] + ([] if compact else [((x, y + 16 * S), "STAGE %d" % k, f_small, "mt")])
            for (tx, ty), t, f, anchor in plates:
                b0 = d.textbbox((tx, ty), t, font=f, anchor=anchor)
                d.rounded_rectangle((b0[0] - 5 * S, b0[1] - 3 * S, b0[2] + 5 * S, b0[3] + 3 * S), radius=5 * S,
                                    fill=(226, 206, 160))
            d.text((x + 2 * S, ny + 2 * S), txt, font=f_name, fill=(250, 240, 215), anchor=nanchor)
            d.text((x, ny), txt, font=f_name, fill=(60, 40, 20), anchor=nanchor)
            if not compact:
                d.text((x, y + 16 * S), "STAGE %d" % k, font=f_small, fill=(90, 70, 50), anchor="mt")
    x, y = node["start"]
    r = 15 * S
    star = [(x + (r if k % 2 == 0 else r * 0.45) * math.cos(math.radians(-90 + 36 * k)),
             y + (r if k % 2 == 0 else r * 0.45) * math.sin(math.radians(-90 + 36 * k))) for k in range(10)]
    d.polygon(star, fill=(255, 210, 60), outline=(255, 250, 235))
    txt = spec["start"]["name"].upper()
    tw = d.textlength(txt, font=f_dest)
    x0 = x - tw - 34 * S
    if x0 < 10 * S:
        x0 = x + 18 * S   # the box would leave the image: to the right of the star
    d.rounded_rectangle((x0, y - 47 * S, x0 + tw + 16 * S, y - 17 * S), radius=7 * S,
                        fill=(14, 22, 44), outline=(255, 210, 60), width=2 * S)
    d.text((x0 + 8 * S + tw / 2, y - 32 * S), txt, font=f_dest, fill=(255, 245, 225), anchor="mm")
    # Title.
    title = spec.get("title", "Coast to Coast").upper()
    d.text((60 * S, 50 * S), title, font=_font(44 * S), fill=(255, 245, 225), anchor="lm")
    sub = spec.get("map", {}).get("subtitle", MAP["subtitle"])
    d.text((62 * S, 92 * S), sub, font=_font(18 * S, bold=False), fill=(170, 185, 215), anchor="lm")
    if route:
        legsd = " > ".join(legs[l]["name"] for l in route)
        d.text((62 * S, H - 50 * S), "ROUTE: " + legsd, font=_font(18 * S), fill=(255, 225, 205), anchor="lm")
    img = img.resize((w, h), Image.LANCZOS)
    img.save(png)
    return png


def ear_clip(poly):
    """Triangles of a simple polygon (list of (x, y)), any winding."""
    pts = list(poly)
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    if area < 0:
        pts = pts[::-1]

    def inside(p, a, b, c):
        def s(p1, p2, p3):
            return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
        d1, d2, d3 = s(p, a, b), s(p, b, c), s(p, c, a)
        return not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0))
    idx = list(range(len(pts)))
    tris = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) <= 0:
                continue  # reflex
            if any(inside(pts[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((a, b, c))
            idx.pop(k)
            break
    if len(idx) == 3:
        tris.append(tuple(pts[i] for i in idx))
    return tris


def write_engine_data(spec, path):
    """route_map.txt: everything in map units 0..1 (x right, y down, aspect kept: x spans 0..1,
    y 0..aspect). Lines: aspect A; land x0 y0 x1 y1 x2 y2 (triangles); lake ...; coast x y ... (closed);
    node <leg id> x y; start x y <name>; edge <from> <to> x y x y ... (curve)."""
    use_map(spec)
    F = Frame(1000.0, 1000.0, margin=0)
    sx = 1.0 / ((F.x1 - F.x0) * F.s)

    def norm(p):
        return ((p[0] - F.ox) * sx, (p[1] - F.oy) * sx)
    lands = [[norm(F(*p)) for p in poly] for poly in MAP["lands"]]
    aspect = (F.y1 - F.y0) / (F.x1 - F.x0)
    out = ["# Route map for OpenScreamer RTX (tools/route_map.py): our own simplified outline", "aspect %.6f" % aspect]
    for land in lands:
        for a, b, c in ear_clip(land):
            out.append("land %.5f %.5f %.5f %.5f %.5f %.5f" % (a + b + c))
    for lake in MAP["lakes"]:
        for a, b, c in ear_clip([norm(F(*p)) for p in lake]):
            out.append("lake %.5f %.5f %.5f %.5f %.5f %.5f" % (a + b + c))
    for land in lands:     # one closed coast line per land mass
        out.append("coast " + " ".join("%.5f %.5f" % p for p in land))
    node = {"start": norm(F(*spec["start"]["map"]))}
    out.append("start %.5f %.5f %s" % (node["start"] + (spec["start"]["name"],)))
    goal = spec.get("map", {}).get("goal", MAP.get("goal"))
    if goal:      # start screen "from <start> to <goal>" (the engine's default: the Atlantic)
        out.append("goal %s" % goal)
    for l in spec["legs"]:
        node[l["id"]] = norm(F(*l["map"]))
        out.append("node %s %.5f %.5f" % ((l["id"],) + node[l["id"]]))
    for a, b in edges(spec):
        pts = curve(node[a], node[b], 0.08 if b.split("-")[1] in ("1",) else -0.05, n=12)
        out.append("edge %s %s %s" % (a, b, " ".join("%.5f %.5f" % p for p in pts)))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("route", nargs="?", default="coast_to_coast")
    ap.add_argument("--out", default=None, help="default: the route's legs folder (coast to coast: work\\agent_coast\\legs)")
    ap.add_argument("--route-driven", help="comma-separated legs to highlight")
    a = ap.parse_args()
    if a.route == "world":
        import route_select
        return route_select.main_world(a.out)
    path = a.route if os.path.isfile(a.route) else os.path.join(TOOLS, "route_layouts", a.route + ".json")
    spec = json.load(open(path))
    if a.out is None:
        a.out = (os.path.join(ROOT, "work", *spec["out"].split("/"), "legs") if spec.get("out")
                 else os.path.join(ROOT, "work", "agent_coast", "legs"))
    os.makedirs(a.out, exist_ok=True)
    print(draw_map(spec, os.path.join(a.out, "route_map.png")))
    if a.route_driven:
        r = a.route_driven.split(",")
        print(draw_map(spec, os.path.join(a.out, "route_map_%s.png" % "_".join(r)), route=r))
    print(write_engine_data(spec, os.path.join(a.out, "route_map.txt")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
