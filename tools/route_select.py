r"""Selection map of the world routes (the engine's `--route-set select` screen, src/RouteSelect.*):
the five routes' own hand-drawn outlines (tools/route_map_outlines.py) on one world map, each
route's land in its colour, its stage nodes as dots, its title.

    python tools\route_map.py world [--out DIR]        (or: python tools\route_select.py [--out DIR])

Writes (DIR, default work\agent_routes):
    routes.txt        engine data: aspect; per route its land triangles, coast loops, nodes, label
                      position, colour, course file (relative to routes.txt), title and line of text
    world_map.png     the same map as art (1600 x 900)
The routes and their course files: ROUTES below; a route whose legs are not exported yet is
listed all the same (the engine says so when it is chosen).
"""

import argparse
import json
import math
import os
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)

import route_map  # noqa: E402
import route_map_outlines as outlines  # noqa: E402

# name, route JSON, outline, colour (RGB 0..255), short line for the screen
ROUTES = [
    ("usa", "usa", "usa", (214, 92, 60), "Pacific to Atlantic: cities, deserts, canyons, prairie, woods"),
    ("samerica", "samerica", "samerica", (70, 160, 90), "Caribbean to Patagonia: jungle, Andes, Atacama, pampas"),
    ("europe", "europe", "europe", (80, 120, 210), "Southern Italy over the Alps to Britain and Scandinavia"),
    ("africa", "africa", "africa", (226, 170, 60), "Mediterranean, Sahara, Sahel, savanna and rainforest"),
    ("asia", "asia", "asia", (190, 80, 150), "Russia, the steppe and Siberia, China, the Himalaya, India"),
]
LON0, LAT0 = 5.0, 12.0
LON_SCALE = math.cos(math.radians(30.0))


def project(lon, lat):
    return ((lon - LON0) * LON_SCALE, -(lat - LAT0))


def load_spec(name):
    path = os.path.join(TOOLS, "route_layouts", name + ".json")
    return json.load(open(path)) if os.path.exists(path) else None


def world_data(out_dir):
    """(aspect, [route dict]) in map units 0..1 (x right, y down; x spans 0..1)."""
    pts = []
    for _name, _j, ol, _c, _t in ROUTES:
        for land in outlines.MAPS[ol]["lands"]:
            pts += [project(*p) for p in land]
    x0, x1 = min(p[0] for p in pts) - 3, max(p[0] for p in pts) + 3
    y0, y1 = min(p[1] for p in pts) - 3, max(p[1] for p in pts) + 3
    s = 1.0 / (x1 - x0)

    def norm(lon, lat):
        x, y = project(lon, lat)
        return ((x - x0) * s, (y - y0) * s)
    routes = []
    for name, jname, ol, col, line in ROUTES:
        spec = load_spec(jname)
        lands = [[norm(*p) for p in land] for land in outlines.MAPS[ol]["lands"]]
        nodes = []
        title = name.upper()
        if spec:
            title = spec.get("title", title)
            nodes = [norm(*spec["start"]["map"])] + [norm(*l["map"]) for l in spec["legs"]]
        cx = sum(p[0] for p in nodes) / len(nodes) if nodes else sum(p[0] for p in lands[0]) / len(lands[0])
        cy = sum(p[1] for p in nodes) / len(nodes) if nodes else sum(p[1] for p in lands[0]) / len(lands[0])
        course = "%s/legs/course.txt" % name
        exported = os.path.exists(os.path.join(out_dir, name, "legs", "course.txt"))
        routes.append({"name": name, "title": title, "line": line, "colour": col, "lands": lands, "nodes": nodes,
                       "label": (cx, cy), "course": course, "exported": exported})
    return (y1 - y0) * s, routes


def write_routes_txt(out_dir):
    aspect, routes = world_data(out_dir)
    out = ["# World routes for OpenScreamer RTX (tools/route_select.py): our own simplified outlines",
           "aspect %.6f" % aspect]
    for r in routes:
        out.append("route %s %.4f %.4f %d %d %d %s | %s | %s" % (
            r["name"], r["label"][0], r["label"][1], *r["colour"], r["course"], r["title"], r["line"]))
        for land in r["lands"]:
            for a, b, c in route_map.ear_clip(land):
                out.append("land %s %.5f %.5f %.5f %.5f %.5f %.5f" % ((r["name"],) + a + b + c))
            out.append("coast %s %s" % (r["name"], " ".join("%.5f %.5f" % p for p in land)))
        for p in r["nodes"]:
            out.append("node %s %.5f %.5f" % ((r["name"],) + p))
    path = os.path.join(out_dir, "routes.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    return path, aspect, routes


def draw_world(out_dir, aspect, routes, selected=None, w=1600):
    from PIL import Image, ImageDraw
    S = 2
    W = w * S
    pad = 40 * S
    mw = W - 2 * pad
    H = int(mw * aspect) + 2 * pad + 90 * S
    img = Image.new("RGB", (W, H), (14, 22, 44))
    d = ImageDraw.Draw(img)

    def P(p):
        return (pad + p[0] * mw, 90 * S + pad + p[1] * mw)
    f_t, f_s = route_map._font(24 * S), route_map._font(15 * S, bold=False)
    d.text((pad, 45 * S), "WORLD ROUTES: CHOOSE YOUR ROAD", font=route_map._font(40 * S), fill=(255, 245, 225), anchor="lm")
    for r in routes:
        on = selected is None or r["name"] == selected
        col = tuple(int(c * (1.0 if on else 0.45) + 40 * (0 if on else 1)) for c in r["colour"])
        for land in r["lands"]:
            q = [P(p) for p in land]
            d.polygon(q, fill=col)
            d.line(q + [q[0]], fill=(248, 236, 206), width=2 * S)
        for p in r["nodes"]:
            x, y = P(p)
            d.ellipse((x - 3 * S, y - 3 * S, x + 3 * S, y + 3 * S), fill=(40, 30, 20))
    for r in routes:
        x, y = P(r["label"])
        tw = max(d.textlength(r["title"].upper(), font=f_t), d.textlength(r["line"], font=f_s))
        d.rounded_rectangle((x - tw / 2 - 10 * S, y - 22 * S, x + tw / 2 + 10 * S, y + 30 * S), radius=7 * S,
                            fill=(14, 22, 44), outline=r["colour"], width=3 * S if r["name"] == selected else S)
        d.text((x, y - 6 * S), r["title"].upper(), font=f_t, fill=(255, 245, 225), anchor="mm")
        d.text((x, y + 17 * S), r["line"], font=f_s, fill=(190, 205, 230), anchor="mm")
    img = img.resize((w, H // S), Image.LANCZOS)
    png = os.path.join(out_dir, "world_map%s.png" % ("" if selected is None else "_" + selected))
    img.save(png)
    return png


def main_world(out_dir=None):
    out_dir = out_dir or os.path.join(ROOT, "work", "agent_routes")
    os.makedirs(out_dir, exist_ok=True)
    path, aspect, routes = write_routes_txt(out_dir)
    print(path)
    print(draw_world(out_dir, aspect, routes))
    for r in routes:
        print("  %-9s %-22s %s" % (r["name"], r["title"], "exported" if r["exported"] else "not exported yet"))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out")
    a = ap.parse_args()
    return main_world(a.out)


if __name__ == "__main__":
    sys.exit(main())
