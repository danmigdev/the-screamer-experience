r"""Illustrated route maps with a monument at every node (the engine's src/RouteArt.*): for one
route, the node icons, the full map (start / finish screens), the progress map, the medallions
and the engine's texture page and data.

    C:\Python312\python.exe tools\route_art.py ROUTE [--out DIR] [--legs DIR] [--reuse-icons]
        ROUTE: coast (coast to coast, integration's course_r4), usa, europe, asia, samerica, africa,
               or all
    C:\Python312\python.exe tools\route_art.py sheet ROUTE      icon sheet of a route (after a run)

Outputs (DIR, default work\agent_experience\route_art\<key>, key = the folder holding the course's legs:
course_r4, usa, europe ...; the engine finds them from the course path, see src/RouteArt.h):
    icons\<node>.png     the icon of every node (RGBA), icons.json how each was chosen
    full.png             the full map 2560 x 1440 (16:9)
    mini.png             the progress map (land only, no labels)
    route_art.png        texture page for the engine: full map + 2 reduced levels, progress map +
                         1 level, medallions at 320 / 160 / 80 px
    route_art.txt        engine data: rectangles of the page, nodes and legs in each view
    sheet_icons.png      every node's medallion with its name and how its icon was chosen

Icons: a kit leg shows one of its allotted landmarks (landmarks_allot.json; the kit's own model);
an original-track leg its most landmark-like structure from its own geometry (routeart/icons.py:
host scan, structures grouped and scored). Those icons come from the games' data: they stay under
work\ (git-ignored), never committed.
"""

import argparse
import json
import math
import os
import sys
import time

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import routeart  # noqa: E402

ROUTES = {
    # name: (route JSON, default legs folder, outline)
    "coast": ("coast_to_coast", r"work\agent_integration\course_r4\legs", "usa"),
    "usa": ("usa", r"work\agent_routes\usa\legs", None),
    "europe": ("europe", r"work\agent_routes\europe\legs", None),
    "asia": ("asia", r"work\agent_routes\asia\legs", None),
    "samerica": ("samerica", r"work\agent_routes\samerica\legs", None),
    "africa": ("africa", r"work\agent_routes\africa\legs", None),
}
OUT_ROOT = os.path.join(ROOT, "work", "agent_experience", "route_art")
# Latitude warps of the illustrated maps ((latitudes), (drawn latitudes)), stronger than the
# vector maps' where the nodes crowd.
WARPS = {"europe": ((34, 48, 72), (34, 60.5, 74.5))}


def art_key(legs_dir):
    """The engine's lookup key: the folder holding legs\\course.txt, else the course folder."""
    d = os.path.normpath(os.path.abspath(legs_dir))
    return os.path.basename(os.path.dirname(d)) if os.path.basename(d).lower() == "legs" else os.path.basename(d)


def read_course(path):
    """Legs of a course.txt: [(id, name, region, lon, lat, children, library)], start, title."""
    legs, start, title = [], None, ""
    cur = None
    for ln in open(path, encoding="utf-8"):
        t = ln.split()
        if not t or t[0].startswith("#"):
            continue
        if t[0] == "course":
            title = " ".join(t[2:])
        elif t[0] == "start":
            start = (float(t[1]), float(t[2]), " ".join(t[3:]))
        elif t[0] == "leg":
            cur = {"index": int(t[1]), "id": t[2], "stage": int(t[3]), "library": t[5],
                   "fork": int(t[9]) == 2, "children": {},
                   "lon": float(t[10]), "lat": float(t[11]), "name": "", "region": ""}
            legs.append(cur)
        elif t[0] == "name" and cur:
            cur["name"] = ln.strip()[5:]
        elif t[0] == "region" and cur:
            cur["region"] = ln.strip()[7:]
        elif t[0] == "arm" and cur and cur["fork"]:
            cur["children"][t[1]] = int(t[2])
        elif t[0] == "next" and cur and not cur["fork"]:
            cur["children"]["next"] = int(t[1])
        elif t[0] == "end":
            cur = None
    return legs, start, title


# ---------------------------------------------------------------------------------------------
# Icons

def candidate_sheet(hs, cands, path, lid, name, used):
    """The best structures of an original leg side by side (how its icon was chosen)."""
    from PIL import Image, ImageDraw
    from routeart import icons as IC
    from routeart import paint as PT
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cw, ch = 300, 330
    sheet = Image.new("RGB", (4 * cw, 60 + ((len(cands) + 3) // 4) * ch), (40, 50, 70))
    d = ImageDraw.Draw(sheet)
    d.text((12, 14), "%s %s: structures of the leg, best first" % (lid, name), font=PT.font("bold", 26), fill=(255, 240, 210))
    for i, c in enumerate(cands):
        im = Image.fromarray(IC.stylise(hs.render(c, 280)), "RGBA")
        x, y = (i % 4) * cw + 10, 60 + (i // 4) * ch
        sheet.paste(im, (x, y), im)
        tag = " (shown on another leg)" if any(_same_look(c["sig"], u) for u in used) else ""
        d.text((x, y + 284), "%d. %s%s" % (i + 1, "/".join(c["kinds"]) or "/".join(c["classes"]), tag),
               font=PT.font("plain", 16), fill=(255, 244, 222))
        d.text((x, y + 304), "h %.0f m, %.0f m wide, %d tris, score %.0f" % (c["height"], c["span"], c["n"], c["score"]),
               font=PT.font("plain", 14), fill=(190, 205, 225))
    sheet.save(path)


def _same_look(a, b):
    """Signatures (height, width, triangles) of the same object, or of an instance of it (the
    same rock spire placed twice: a metre or two apart in size, a triangle or two)."""
    return abs(a[2] - b[2]) <= max(2, 0.03 * max(a[2], b[2])) and abs(a[1] - b[1]) <= 4


def make_icons(spec, legs, legs_dir, out, reuse=False, log=print, candidates=True):
    import numpy as np
    from PIL import Image
    from routeart import icons as IC
    from routeart import paint as PT
    os.makedirs(os.path.join(out, "icons"), exist_ok=True)
    info_path = os.path.join(out, "icons", "icons.json")
    info = json.load(open(info_path)) if (reuse and os.path.exists(info_path)) else {}
    allot_path = os.path.join(legs_dir, "landmarks_allot.json")
    allot = json.load(open(allot_path))["allotment"] if os.path.exists(allot_path) else {}
    kits = {l["id"]: l.get("kit") for l in spec["legs"]}
    result = {}
    used = set()     # signatures of the structures shown (an original section in two legs)
    for lid, h in info.items():
        if reuse and h.get("sig"):
            used.add(tuple(h["sig"]))
    png = os.path.join(out, "icons", "start.png")
    if not (reuse and os.path.exists(png)):
        Image.fromarray(IC.stylise(PT.star_icon(512), outline=4, shadow=False)).save(png)
    result["start"] = {"source": "drawn", "what": "start flag"}
    for l in legs:
        lid = l["id"]
        png = os.path.join(out, "icons", lid + ".png")
        if reuse and os.path.exists(png) and lid in info:
            result[lid] = info[lid]
            continue
        t0 = time.time()
        kit = kits.get(lid)
        tags = allot.get(lid, [])
        img, how = None, None
        if kit and tags:
            pick = IC.pick_kit_landmark(kit, tags)
            if pick:
                tag, el, pr = pick
                img = IC.render_proto_icon(pr, 512)
                how = {"source": "kit", "kit": kit, "landmark": tag, "allotted": tags}
        if img is None:
            scrm = os.path.join(legs_dir, lid + ".scrm")
            try:
                hs = IC.HostScan(scrm, cache=os.path.join(out, "cache", lid + ".pkl"), log=log)
                cands = hs.clusters
            except Exception as e:   # a leg being rewritten by another job, a missing file
                log("    %s: host scan failed (%s)" % (lid, e))
                cands = []
            fresh = [c for c in cands if not any(_same_look(c["sig"], u) for u in used)]
            if candidates and cands:
                candidate_sheet(hs, cands[:8], os.path.join(out, "candidates", lid + ".png"), lid, l["name"], used)
            if fresh:
                c = fresh[0]
                used.add(c["sig"])
                img = hs.render(c, 512)
                how = {"source": "leg geometry", "what": IC.describe(c), "candidates": len(cands),
                       "rank": next(i for i, x in enumerate(cands) if x is c) + 1, "sig": list(c["sig"])}
                if kit:
                    how["note"] = "kit leg without allotted landmarks"
            else:
                img = PT.star_icon(512)
                how = {"source": "drawn", "what": "no structure found"}
        img = IC.stylise(img)
        Image.fromarray(img).save(png)
        how["seconds"] = round(time.time() - t0, 1)
        result[lid] = how
        log("    %s %-22s %s" % (lid, l["name"], how.get("landmark") or how.get("what")))
    json.dump(result, open(info_path, "w"), indent=1)
    return result


# ---------------------------------------------------------------------------------------------
# Maps, medallions, texture page

def build(name, legs_dir=None, out=None, reuse=False, log=print):
    import numpy as np
    from PIL import Image
    import route_map as RM
    import route_map_outlines as outlines
    from routeart import compose as C
    from routeart import geo
    from routeart import paint as PT
    spec_name, default_legs, outline = ROUTES[name]
    spec = json.load(open(os.path.join(TOOLS, "route_layouts", spec_name + ".json")))
    legs_dir = os.path.join(ROOT, legs_dir or default_legs)
    out = out or os.path.join(OUT_ROOT, art_key(legs_dir))
    os.makedirs(out, exist_ok=True)
    course = os.path.join(legs_dir, "course.txt")
    legs, start, title = read_course(course)
    t0 = time.time()
    log("%s: %d legs from %s -> %s" % (name, len(legs), course, out))
    if outline:
        spec = dict(spec)
        spec["map"] = dict(spec.get("map", {}), outline=outline)
    mapdef = RM.use_map(spec)
    mkey = spec.get("map", {}).get("outline", "usa")
    if mkey in WARPS:      # our own map: Italy and the Alps larger still (nine nodes there)
        RM.MAP = mapdef = dict(mapdef, lat_warp=WARPS[mkey])
    feat = geo.FEATURES[mkey]
    by_id = {l["id"]: l for l in spec["legs"]}
    # icons
    log("  icons")
    how = make_icons(spec, legs, legs_dir, out, reuse=reuse, log=log)
    # nodes and edges
    nodes = [C.Node("start", start[0], start[1], start[2], "", "start", 0, label=start[2])]
    ids = {leg["index"]: leg["id"] for leg in legs}
    for l in legs:
        sl = by_id.get(l["id"], {})
        dest = not l["fork"] and not l["children"]
        label = (sl.get("finish", {}) or {}).get("text", l["name"]) if dest else l["name"]
        nodes.append(C.Node(l["id"], l["lon"], l["lat"], l["name"], l["region"], "dest" if dest else "stage",
                            l["stage"], label=label))
    edges = [("start", legs[0]["id"])]
    for l in legs:
        edges.extend((l["id"], ids[c]) for c in l["children"].values() if c in ids)
    sub = spec.get("map", {}).get("subtitle", mapdef.get("subtitle", ""))
    sub = sub.replace("5 stages, 15 legs: ", "")
    icon_img = {n.id: Image.open(os.path.join(out, "icons", n.id + ".png")) for n in nodes}
    seed = sum(ord(c) for c in name) * 7 + 3
    # full map
    log("  full map")
    art = C.MapArt(RM, mapdef, feat, nodes, edges, title or spec.get("title", ""), sub, 2560, 1440, seed, log=log)
    dense = mkey in ("europe", "samerica")
    art.layout(medal=(42, 48, 44) if dense else (52, 58, 50), gap=16 if dense else 10)
    medals_map = {}
    for n in nodes:
        medals_map[n.id] = PT.medallion(icon_img[n.id], n.r, biome="city" if n.kind == "start" else n.biome,
                                        number=None if n.kind == "start" else n.stage, flag=n.kind == "dest")
    full = art.paint(medals_map)
    full.save(os.path.join(out, "full.png"))
    # progress map
    log("  progress map")
    mw, mh = C.MapArt.mini_size(RM, mapdef, nodes, 1024)
    mini_nodes = [C.Node(n.id, n.lon, n.lat, n.name, n.region, n.kind, n.stage, n.label) for n in nodes]
    mini = C.MapArt(RM, mapdef, feat, mini_nodes, edges, "", "", mw, mh, seed, log=log, mini=True, k=0.75)
    mini.layout()
    mini_img = mini.paint({})
    mini_img.save(os.path.join(out, "mini.png"))
    # medallions for the screens (320 px sprites)
    log("  medallions and texture page")
    sprites = {}
    for n in nodes:
        sprites[n.id] = PT.medallion(icon_img[n.id], 320 / (2 * 1.22), biome="city" if n.kind == "start" else n.biome,
                                     number=None if n.kind == "start" else n.stage, flag=n.kind == "dest")
    write_page(out, full, mini_img, sprites, art, mini, nodes, edges, how, log)
    icon_sheet(out, nodes, sprites, how, title or spec.get("title", ""))
    log("  %s done in %.0f s" % (name, time.time() - t0))
    return out


def _levels(img, n):
    out = [img]
    for _ in range(n):
        w, h = out[-1].size
        out.append(out[-1].resize((max(1, w // 2), max(1, h // 2)), _lanczos()))
    return out


def _lanczos():
    from PIL import Image
    return Image.LANCZOS


def write_page(out, full, mini_img, sprites, art, mini, nodes, edges, how, log):
    """route_art.png (shelf-packed, 2-pixel gutters, width 2560) and route_art.txt."""
    from PIL import Image
    items = []    # (key, image)
    for k, im in enumerate(_levels(full, 2)):
        items.append((("full", k), im))
    for k, im in enumerate(_levels(mini_img, 1)):
        items.append((("mini", k), im))
    for n in nodes:
        for k, im in enumerate(_levels(sprites[n.id], 2)):
            items.append((("medal", n.id, k), im))
    PW = 2560
    G = 2
    order = sorted(range(len(items)), key=lambda i: -items[i][1].size[1])
    rects = {}
    x = y = sh = 0
    for i in order:
        key, im = items[i]
        w, h = im.size
        if x + w + G > PW:
            y += sh + G
            x, sh = 0, 0
        rects[key] = (x, y, w, h)
        x += w + G
        sh = max(sh, h)
    PH = y + sh
    page = Image.new("RGBA", (PW, PH), (0, 0, 0, 0))
    for key, im in items:
        rx, ry, w, h = rects[key]
        page.paste(im.convert("RGBA"), (rx, ry))
    page.save(os.path.join(out, "route_art.png"))
    L = ["# Route art for OpenScreamer RTX (tools/route_art.py): our own illustrated map; rects in pixels of the page",
         "page route_art.png %d %d" % (PW, PH)]
    for view, nlev in (("full", 3), ("mini", 2)):
        L.append("view %s %s" % (view, " ".join("%d %d %d %d" % rects[(view, k)] for k in range(nlev))))
    for n in nodes:
        L.append("medal %s %.4f %s" % (n.id, 1.0 / (2 * 1.22), " ".join("%d %d %d %d" % rects[("medal", n.id, k)]
                                                                        for k in range(3))))
    for view, a in (("full", art), ("mini", mini)):
        W, H = a.W, a.H
        for n0 in nodes:
            n = a.nodes[n0.id]     # this view's own placement
            L.append("node %s %s %.5f %.5f %.5f" % (view, n.id, n.x / W, n.y / H, n.r / W))
        for e in edges:
            na, nb = a.nodes[e[0]], a.nodes[e[1]]
            from routeart import paint as PT
            pts = PT.trim(a.curves[e], na.r * 0.92, nb.r * 0.92) if view == "full" else a.curves[e]
            pts = pts[::2] if len(pts) > 30 else pts
            L.append("edge %s %s %s %s" % (view, e[0], e[1], " ".join("%.5f %.5f" % (p[0] / W, p[1] / H) for p in pts)))
    for n in nodes:
        h = how.get(n.id, {})
        L.append("icon %s %s" % (n.id, (h.get("landmark") or h.get("what") or "-").replace("\n", " ")))
    with open(os.path.join(out, "route_art.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    log("    route_art.png %dx%d, %d sprites" % (PW, PH, len(items)))


def icon_sheet(out, nodes, sprites, how, title):
    from PIL import Image, ImageDraw
    from routeart import paint as PT
    cols = 4
    cw, ch = 470, 470
    rows = (len(nodes) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cw + 40, rows * ch + 110), (34, 44, 64))
    d = ImageDraw.Draw(sheet)
    d.text((24, 22), "%s: node icons" % title, font=PT.font("title", 44), fill=(255, 240, 210))
    for i, n in enumerate(nodes):
        x, y = 20 + (i % cols) * cw, 90 + (i // cols) * ch
        sp = sprites[n.id]
        sheet.paste(sp, (int(x + (cw - sp.size[0]) / 2), y), sp)
        d.text((x + cw / 2, y + 330), "%s  %s" % ("" if n.id == "start" else n.id, n.name), font=PT.font("bold", 26),
               fill=(255, 244, 222), anchor="mm")
        h = how.get(n.id, {})
        src = h.get("source", "")
        what = h.get("landmark") or h.get("what") or ""
        d.text((x + cw / 2, y + 366), src, font=PT.font("plain", 20), fill=(170, 200, 230), anchor="mm")
        for j, part in enumerate(_wrap(what, 44)[:2]):
            d.text((x + cw / 2, y + 394 + j * 24), part, font=PT.font("plain", 19), fill=(200, 210, 220), anchor="mm")
    sheet.save(os.path.join(out, "sheet_icons.png"))


def _wrap(s, n):
    out, cur = [], ""
    for w in s.split():
        if len(cur) + len(w) + 1 > n:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        out.append(cur)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("route")
    ap.add_argument("--out")
    ap.add_argument("--legs")
    ap.add_argument("--reuse-icons", action="store_true")
    a = ap.parse_args()
    routeart.low_priority()
    names = list(ROUTES) if a.route == "all" else [a.route]
    for n in names:
        build(n, a.legs, a.out, reuse=a.reuse_icons)
    return 0


if __name__ == "__main__":
    sys.exit(main())
