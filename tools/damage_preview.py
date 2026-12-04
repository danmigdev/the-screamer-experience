"""CPU previews and mesh checks of the car damage dumps (OpenScreamerRTX --damage-dump DIR).

Reads the PLY files written by CarDamage::DumpCar (rest_model<M>.ply, car<K>_<n>_<label>.ply,
car<K>_end.ply) and writes, without any GPU:
  - sheet_<label>.png: the followed car before and after each scripted impact, flat-shaded from
    several sides, plus a heat map of what moved in that impact;
  - sheet_all_cars.png: every car at the end of the run next to its undamaged model;
  - checks.txt: per dump, watertightness (coincident vertices stay together, open-edge length),
    flipped faces, stretched edges (spikes), largest displacement, vertex normals against the
    deformed faces (pointing out), and where / which way each impact pushed the body.

Model space of the dumps is Direct3D's left-handed one: nose at -Z, +X = the car's left, +Y up.
Images are rendered right-handed (z negated), so nothing is mirrored.

Usage: python damage_preview.py DUMP_DIR [--out OUT_DIR]
"""

import argparse
import glob
import math
import os
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFont


# ---- PLY ---------------------------------------------------------------------------------------

class Mesh:
    def __init__(self, path):
        self.path = path
        self.name = os.path.splitext(os.path.basename(path))[0]
        with open(path, "r") as f:
            header = []
            while True:
                line = f.readline()
                header.append(line.strip())
                if line.strip() == "end_header":
                    break
            nv = int(next(h for h in header if h.startswith("element vertex")).split()[2])
            nf = int(next(h for h in header if h.startswith("element face")).split()[2])
            self.comment = " ".join(h[8:] for h in header if h.startswith("comment OpenScreamer"))
            vtx = np.loadtxt(f, max_rows=nv, dtype=np.float64, ndmin=2)
            fac = np.loadtxt(f, max_rows=nf, dtype=np.int64, ndmin=2)
        self.pos = vtx[:, 0:3]
        self.normal = vtx[:, 3:6]
        self.rest = vtx[:, 6:9]
        self.rest_normal = vtx[:, 9:12]
        self.scuff, self.crack, self.dark = vtx[:, 12], vtx[:, 13], vtx[:, 14]
        self.flags = vtx[:, 15].astype(np.int64)
        self.lamp = vtx[:, 16].astype(np.int64)
        self.lit = vtx[:, 17].astype(np.int64)
        self.faces = fac[:, 1:4]
        self.part = fac[:, 4]
        self.color = fac[:, 5:8] / 255.0
        m = re.search(r"car (\d+) model (\d+) (\S+) t ([0-9.]+)", self.comment)
        self.car, self.model, self.label, self.time = (int(m.group(1)), int(m.group(2)), m.group(3), float(m.group(4))) if m else (-1, -1, "?", 0.0)


# ---- Geometry checks -------------------------------------------------------------------------

def face_normals(p, f):
    return np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])


def open_edge_length(p, f):
    """Edges used by one triangle, vertices matched by exact position."""
    keys = np.unique(p, axis=0, return_inverse=True)[1].reshape(-1)
    e = np.concatenate([keys[f[:, [0, 1]]], keys[f[:, [1, 2]]], keys[f[:, [2, 0]]]])
    e = e[e[:, 0] != e[:, 1]]
    e.sort(axis=1)
    uniq, idx, counts = np.unique(e, axis=0, return_index=True, return_counts=True)
    ends = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    ends = ends[(keys[ends[:, 0]] != keys[ends[:, 1]])]
    one = idx[counts == 1]
    return float(np.linalg.norm(p[ends[one, 0]] - p[ends[one, 1]], axis=1).sum()), int((counts == 1).sum())


def check(mesh, before=None):
    """Returns a dict of checks of a deformed dump (body faces; hidden lamp faces left out)."""
    body = mesh.part == 0
    f = mesh.faces[body]
    out = {}
    disp = np.linalg.norm(mesh.pos - mesh.rest, axis=1)
    out["max_displacement_m"] = float(disp.max())
    out["moved_vertices"] = int((disp > 1e-4).sum())
    # Coincident rest vertices (other polygons, the lit lamp faces, same corner) must stay together.
    torn = (mesh.flags & 2) != 0
    keys = np.unique(mesh.rest, axis=0, return_inverse=True)[1].reshape(-1)
    pos = mesh.pos
    spread = 0.0
    if len(keys):
        order = np.argsort(keys, kind="stable")
        k, p = keys[order], pos[order]
        first = np.searchsorted(k, k)
        spread = float(np.abs(p - p[first]).max())
    out["coincident_spread_m"] = spread
    rest_open, rest_open_n = open_edge_length(mesh.rest, f)
    def_open, def_open_n = open_edge_length(mesh.pos, f)
    out["open_edges_rest"] = f"{rest_open_n} ({rest_open:.3f} m)"
    out["open_edges_deformed"] = f"{def_open_n} ({def_open:.3f} m)"
    torn_faces = torn[f].all(axis=1)
    if torn_faces.any():
        out["torn_panel_perimeter_m"] = open_edge_length(mesh.rest, f[torn_faces])[0]
    # Flipped faces and spikes.
    nr = face_normals(mesh.rest, f)
    nd = face_normals(mesh.pos, f)
    ar, ad = np.linalg.norm(nr, axis=1), np.linalg.norm(nd, axis=1)
    valid = (ar > 1e-10) & (ad > 1e-10)
    cosang = (nr[valid] * nd[valid]).sum(axis=1) / (ar[valid] * ad[valid])
    out["flipped_faces"] = int((cosang < 0.0).sum())
    out["faces_turned_over_60deg"] = int((cosang < 0.5).sum())
    out["max_face_turn_deg"] = float(np.degrees(np.arccos(np.clip(cosang.min(), -1, 1)))) if len(cosang) else 0.0
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    lr = np.linalg.norm(mesh.rest[e[:, 0]] - mesh.rest[e[:, 1]], axis=1)
    ld = np.linalg.norm(mesh.pos[e[:, 0]] - mesh.pos[e[:, 1]], axis=1)
    ok = lr > 0.02  # edges of at least 2 cm (slivers stretch a lot in relative terms, nothing visible)
    ratio = ld[ok] / lr[ok]
    out["max_edge_stretch"] = float(ratio.max())
    out["min_edge_stretch"] = float(ratio.min())
    out["max_edge_m"] = float(ld.max())
    grow = ld - lr
    i = int(np.argmax(grow))
    out["max_edge_growth_m"] = f"{grow[i]:.3f} ({lr[i]:.3f} -> {ld[i]:.3f} m at rest {np.round(mesh.rest[e[i, 0]], 2).tolist()})"
    j = np.flatnonzero(ok)[int(np.argmax(ratio))]
    out["max_stretch_edge"] = f"{lr[j]:.3f} -> {ld[j]:.3f} m at rest {np.round(mesh.rest[e[j, 0]], 2).tolist()}"
    # Vertex normals against the deformed faces around them: same side as in the rest mesh
    # (the exporter's normals point out of the body).
    acc_d = np.zeros_like(mesh.pos)
    acc_r = np.zeros_like(mesh.pos)
    for c in range(3):
        np.add.at(acc_d, f[:, c], nd)
        np.add.at(acc_r, f[:, c], nr)
    used = np.zeros(len(mesh.pos), bool)
    used[f.reshape(-1)] = True
    sd = np.sign((acc_d * mesh.normal).sum(axis=1))
    sr = np.sign((acc_r * mesh.rest_normal).sum(axis=1))
    agree = (sd == sr) | (sr == 0)
    out["normals_checked"] = int(used.sum())
    out["normals_flipped"] = int((~agree & used).sum())
    nn = mesh.normal / np.maximum(np.linalg.norm(mesh.normal, axis=1, keepdims=True), 1e-12)
    rn = mesh.rest_normal / np.maximum(np.linalg.norm(mesh.rest_normal, axis=1, keepdims=True), 1e-12)
    turn = np.degrees(np.arccos(np.clip((nn * rn).sum(axis=1), -1, 1)))
    out["max_normal_turn_deg"] = float(turn[used].max())
    out["normal_length_min"] = float(np.linalg.norm(mesh.normal[used], axis=1).min())
    # What this impact did: displacement since the previous dump.
    if before is not None and len(before.pos) == len(mesh.pos):
        d = mesh.pos - before.pos
        w = np.linalg.norm(d, axis=1)
        if w.max() > 1e-4:
            sel = w > 0.25 * w.max()
            c = (mesh.rest[sel] * w[sel, None]).sum(axis=0) / w[sel].sum()
            m = (d[sel]).sum(axis=0)
            m /= max(np.linalg.norm(m), 1e-12)
            out["impact_centre_model"] = [round(float(x), 3) for x in c]
            out["impact_push_dir_model"] = [round(float(x), 3) for x in m]
            out["impact_max_m"] = float(w.max())
            lo, hi = before.rest.min(axis=0), before.rest.max(axis=0)
            rel = (c - (lo + hi) / 2) / ((hi - lo) / 2)
            out["impact_centre_rel"] = [round(float(x), 2) for x in rel]
            out["impact_where"] = describe_where(rel)
            out["impact_push"] = describe_dir(m)
    out["lamp_faces_hidden"] = int(((mesh.flags[mesh.faces[mesh.part == 1]] & 4) != 0).all(axis=1).sum())
    out["torn_vertices"] = int(torn.sum())
    return out


def describe_where(rel):
    x, _, z = rel
    long = "front" if z < -0.4 else ("rear" if z > 0.4 else "middle")
    side = "left" if x > 0.4 else ("right" if x < -0.4 else "centre")
    return f"{long} {side}"


def describe_dir(d):
    names = []
    if d[2] > 0.35:
        names.append("backwards (+Z)")
    if d[2] < -0.35:
        names.append("forwards (-Z)")
    if d[0] > 0.35:
        names.append("to the left (+X)")
    if d[0] < -0.35:
        names.append("to the right (-X)")
    if abs(d[1]) > 0.35:
        names.append("up" if d[1] > 0 else "down")
    return " and ".join(names) if names else "mixed"


# ---- Rendering ---------------------------------------------------------------------------------

VIEWS = {
    "front 3/4 left": (0.75, 0.45, 0.75),
    "front 3/4 right": (-0.75, 0.45, 0.75),
    "rear 3/4 left": (0.75, 0.45, -0.75),
    "rear 3/4 right": (-0.75, 0.45, -0.75),
    "left": (1.0, 0.12, 0.0),
    "right": (-1.0, 0.12, 0.0),
    "front": (0.0, 0.2, 1.0),
    "rear": (0.0, 0.2, -1.0),
    "top": (0.0, 1.0, 0.0),
}


def camera(d):
    z = np.array(d, float)
    z /= np.linalg.norm(z)
    up = np.array([0.0, 0.0, 1.0]) if abs(z[1]) > 0.95 else np.array([0.0, 1.0, 0.0])
    x = np.cross(up, z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    return np.stack([x, y, z])


def face_colors(mesh, heat=None, heat_max=0.4, plain=False):
    f = mesh.faces
    col = mesh.color.copy()
    if plain:
        hidden = (mesh.flags[f] & 4).astype(bool).all(axis=1)
        return np.tile(np.array([0.8, 0.8, 0.82]), (len(f), 1)), hidden
    if heat is not None:
        import matplotlib
        h = np.clip(heat[f].mean(axis=1) / heat_max, 0, 1)
        cmap = matplotlib.colormaps["inferno"]
        hc = cmap(0.15 + 0.85 * h)[:, :3]
        return np.where((h > 0.01)[:, None], hc, np.array([0.78, 0.78, 0.8])), np.zeros(len(f), bool)
    flags = mesh.flags[f]
    glass = (flags & 1).astype(bool).any(axis=1)
    torn = (flags & 2).astype(bool).all(axis=1)
    hidden = (flags & 4).astype(bool).all(axis=1)
    scuff = mesh.scuff[f].mean(axis=1)
    crack = mesh.crack[f].mean(axis=1)
    dark = mesh.dark[f].mean(axis=1)
    metal = np.array([0.68, 0.69, 0.71])
    primer = np.array([0.52, 0.53, 0.50])
    s = np.clip((scuff - 0.15) / 0.6, 0, 1)[:, None]
    col = np.where(glass[:, None], col, col * (1 - s) + (primer * 0.4 + metal * 0.6) * s)
    c = np.clip(crack, 0, 1)[:, None]
    col = np.where(glass[:, None], col * (1 - 0.6 * c) + np.array([0.9, 0.92, 0.95]) * 0.6 * c, col)
    col = col * (1 - 0.75 * dark[:, None])
    col = np.where(torn[:, None], np.array([0.17, 0.17, 0.18]), col)
    return np.clip(col, 0, 1), hidden


def render(mesh, view, size, scale, centre, positions=None, heat=None, title=None, ss=2, plain=False, light=None):
    """view: a VIEWS name or a direction towards the camera (model space, left-handed)."""
    p = (mesh.pos if positions is None else positions) - centre
    p = p * np.array([1.0, 1.0, -1.0])  # left-handed model space -> right-handed
    d = VIEWS[view] if isinstance(view, str) else (view[0], view[1], -view[2])
    R = camera(d)
    q = p @ R.T
    W, H = size[0] * ss, size[1] * ss
    sx = W / 2 + q[:, 0] * scale * ss
    sy = H / 2 - q[:, 1] * scale * ss
    f = mesh.faces
    col, hidden = face_colors(mesh, heat, plain=plain)
    n = face_normals(q, f)
    nl = np.linalg.norm(n, axis=1)
    n = n / np.maximum(nl, 1e-12)[:, None]
    light = np.array([-0.35, 0.55, 0.76] if light is None else light, float)
    light /= np.linalg.norm(light)
    shade = (0.18 + 0.82 * np.abs(n @ light)) if plain else (0.30 + 0.70 * np.abs(n @ light))
    rgb = np.clip(col * shade[:, None], 0, 1)
    depth = q[f, 2].mean(axis=1)
    order = np.argsort(depth)
    img = Image.new("RGB", (W, H), (236, 238, 242))
    dr = ImageDraw.Draw(img)
    for i in order:
        if hidden[i] or nl[i] < 1e-12:
            continue
        a, b, c = f[i]
        r, g, bl = (rgb[i] * 255).astype(int)
        dr.polygon([(sx[a], sy[a]), (sx[b], sy[b]), (sx[c], sy[c])], fill=(r, g, bl))
    img = img.resize(size, Image.LANCZOS)
    if title:
        ImageDraw.Draw(img).text((6, 4), title, fill=(20, 20, 30), font=FONT)
    return img


def slice_mesh(p, f, origin, normal):
    """Segments where the triangles cross the plane (origin, normal): (k, 2, 3) points."""
    d = (p - origin) @ normal
    td = d[f]
    cross = (td.min(axis=1) < 0) & (td.max(axis=1) > 0)
    f = f[cross]
    td = td[cross]
    pts = []
    for a, b in ((0, 1), (1, 2), (2, 0)):
        da, db = td[:, a], td[:, b]
        ok = (da < 0) != (db < 0)
        t = np.where(ok, da / np.where(ok, da - db, 1.0), 0.0)
        q = p[f[:, a]] + (p[f[:, b]] - p[f[:, a]]) * t[:, None]
        pts.append((ok, q))
    segs = []
    for i in range(len(f)):
        qs = [q[i] for ok, q in pts if ok[i]]
        if len(qs) >= 2:
            segs.append((qs[0], qs[1]))
    return np.array(segs) if segs else np.zeros((0, 2, 3))


def section_plot(before, after, centre, push, size):
    """Two cross-sections through the impact: horizontal at its height, vertical along the push."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    fig, axes = plt.subplots(1, 2, figsize=(size[0] / 100, size[1] / 100), dpi=100)
    up = np.array([0.0, 1.0, 0.0])
    horiz = np.array([push[0], 0.0, push[2]])
    if np.linalg.norm(horiz) < 1e-6:
        horiz = np.array([0.0, 0.0, 1.0])
    horiz /= np.linalg.norm(horiz)
    planes = [
        ("horizontal at the impact (x right = +X, y = +Z)", up, np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0])),
        ("vertical along the push (x = push, y = up)", np.cross(horiz, up), horiz, up),
    ]
    fb, fa = before.faces[before.part == 0], after.faces[after.part == 0]
    for ax, (name, n, u, v) in zip(axes, planes):
        n = n / np.linalg.norm(n)
        for mesh, f, colour, width in ((before, fb, "0.55", 1.4), (after, fa, "tab:red", 1.0)):
            s = slice_mesh(mesh.pos, f, centre, n)
            if len(s):
                xy = np.stack([(s - centre) @ u, (s - centre) @ v], axis=-1)
                ax.add_collection(LineCollection(xy, colors=colour, linewidths=width))
        r = 1.2
        ax.set_xlim(-r, r)
        ax.set_ylim(-r * 0.62, r * 0.62)
        ax.set_aspect("equal")
        ax.plot([0], [0], "k+", ms=8)
        ax.arrow(-0.7 * np.dot(push, u), -0.7 * np.dot(push, v), 0.45 * np.dot(push, u), 0.45 * np.dot(push, v),
                 width=0.01, color="tab:blue", length_includes_head=True)
        ax.set_title(name + "  grey: before, red: after, blue: push", fontsize=8)
        ax.tick_params(labelsize=7)
        ax.grid(True, lw=0.3)
    fig.tight_layout(pad=0.3)
    fig.canvas.draw()
    img = Image.frombuffer("RGBA", fig.canvas.get_width_height(), fig.canvas.buffer_rgba()).convert("RGB")
    plt.close(fig)
    return img.resize(size, Image.LANCZOS)


def load_font():
    for name in ("consola.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, 14)
        except OSError:
            pass
    return ImageFont.load_default()


FONT = None


def sheet(rows, cols, cell, title):
    W = cols * cell[0]
    H = rows * cell[1] + 30
    img = Image.new("RGB", (W, H), (255, 255, 255))
    ImageDraw.Draw(img).text((8, 7), title, fill=(0, 0, 0), font=FONT)
    return img


def main():
    global FONT
    ap = argparse.ArgumentParser()
    ap.add_argument("dump")
    ap.add_argument("--out", default=None)
    ap.add_argument("--size", default="300x210")
    args = ap.parse_args()
    out = args.out or os.path.join(args.dump, "previews")
    os.makedirs(out, exist_ok=True)
    FONT = load_font()
    cell = tuple(int(v) for v in args.size.split("x"))

    rest = {}
    for p in sorted(glob.glob(os.path.join(args.dump, "rest_model*.ply"))):
        m = Mesh(p)
        rest[m.model] = m
    seq = sorted(glob.glob(os.path.join(args.dump, "car*_[0-9]*_*.ply")),
                 key=lambda s: int(re.search(r"_(\d+)_", os.path.basename(s)).group(1)))
    ends = sorted(glob.glob(os.path.join(args.dump, "car*_end.ply")),
                  key=lambda s: int(re.search(r"car(\d+)_end", os.path.basename(s)).group(1)))

    lines = ["Car damage dump checks: " + os.path.abspath(args.dump), ""]
    for m in rest.values():
        lines.append(f"{m.name}: open edges {open_edge_length(m.rest, m.faces[m.part == 0])[0]:.3f} m, "
                     f"{len(m.pos)} vertices, {int((m.part == 0).sum())} body + {int((m.part == 1).sum())} lamp faces")
    lines.append("")

    # Scripted impacts on the followed car: before / after / heat, per impact.
    focus = {
        "front": ["front 3/4 left", "front", "front 3/4 right", "top"],
        "side": ["front 3/4 left", "left", "rear 3/4 left", "top"],
        "rear": ["rear 3/4 left", "rear", "rear 3/4 right", "top"],
        "heavy_front_right": ["front 3/4 right", "front", "right", "top"],
        "scrape": ["front 3/4 right", "right", "rear 3/4 right", "top"],
        "heavy_rear": ["rear 3/4 left", "rear", "rear 3/4 right", "top"],
    }
    prev = None
    for path in seq:
        m = Mesh(path)
        base = rest.get(m.model)
        before = prev if prev is not None and prev.car == m.car else base
        res = check(m, before)
        lines.append(f"{m.name} ({m.label}, t {m.time:.2f} s):")
        for k, v in res.items():
            lines.append(f"    {k}: {v}")
        views = focus.get(m.label, ["front 3/4 left", "left", "rear 3/4 right", "top"])
        allp = np.concatenate([base.rest, m.pos])
        centre = (allp.min(axis=0) + allp.max(axis=0)) / 2
        radius = np.linalg.norm(allp - centre, axis=1).max()
        scale = 0.5 * min(cell) / radius * 1.05
        title = (f"car {m.car} (model {m.model}): {m.label.replace('_', ' ')} impact, t {m.time:.2f} s - "
                 f"moved {res.get('impact_max_m', 0):.2f} m at the {res.get('impact_where', '?')}, pushed "
                 f"{res.get('impact_push', '?')}; flipped faces {res['flipped_faces']}, coincident gap "
                 f"{res['coincident_spread_m']:.1e} m")
        sh = sheet(5, len(views), cell, title)
        sh = sh.resize((sh.width, sh.height + cell[1] // 4))
        sh.paste((255, 255, 255), (0, 30 + 4 * cell[1], sh.width, sh.height))
        heat = np.linalg.norm(m.pos - before.pos, axis=1)
        for c, v in enumerate(views):
            sh.paste(render(before, v, cell, scale, centre, title=f"before - {v}"), (c * cell[0], 30))
            sh.paste(render(m, v, cell, scale, centre, title=f"after - {v}"), (c * cell[0], 30 + cell[1]))
            sh.paste(render(m, v, cell, scale, centre, heat=heat,
                            title=f"moved (0..{max(heat.max(), 0.01):.2f} m) - {v}"), (c * cell[0], 30 + 2 * cell[1]))
        # Close-ups from outside the impact (a little from the side and above), the shape alone in
        # grey under grazing light, and the cross-sections.
        if "impact_centre_model" in res:
            ic = np.array(res["impact_centre_model"])
            push = np.array(res["impact_push_dir_model"])
            side = np.cross(push, [0.0, 1.0, 0.0])
            side = side / max(np.linalg.norm(side), 1e-9)
            look = -push + 0.55 * side + np.array([0.0, 0.45, 0.0])
            zoom = 0.5 * min(cell) / 1.25
            row = 30 + 3 * cell[1]
            graze = (0.8, 0.5, 0.35)
            sh.paste(render(before, tuple(look), cell, zoom, ic, plain=True, light=graze, title="before - shape"), (0, row))
            sh.paste(render(m, tuple(look), cell, zoom, ic, plain=True, light=graze, title="after - shape"), (cell[0], row))
            sh.paste(render(m, tuple(look), cell, zoom, ic, title="after - close-up"), (2 * cell[0], row))
            if len(views) > 3:
                sh.paste(render(m, tuple(look), cell, zoom, ic, heat=heat, title="moved - close-up"), (3 * cell[0], row))
            sh.paste(section_plot(before, m, ic, push, (len(views) * cell[0], cell[1] + cell[1] // 4)),
                     (0, row + cell[1]))
        name = os.path.join(out, f"sheet_{os.path.basename(path)[:-4]}.png")
        sh.save(name)
        lines.append(f"    sheet: {name}")
        prev = m

    # Every car at the end of the run.
    if ends:
        cars = [Mesh(p) for p in ends]
        cols = 5
        rows = 2 * math.ceil(len(cars) / cols)
        sh = sheet(rows, cols, cell, "All cars at the end of the run (top: undamaged model, bottom: damaged car)")
        for i, m in enumerate(cars):
            base = rest.get(m.model)
            res = check(m, None)
            lines.append(f"{m.name} (end, t {m.time:.2f} s):")
            for k, v in res.items():
                lines.append(f"    {k}: {v}")
            allp = np.concatenate([base.rest, m.pos])
            centre = (allp.min(axis=0) + allp.max(axis=0)) / 2
            radius = np.linalg.norm(allp - centre, axis=1).max()
            scale = 0.5 * min(cell) / radius * 1.05
            # Look at the side of the worst damage.
            disp = np.linalg.norm(m.pos - m.rest, axis=1)
            w = m.rest[disp > 0.5 * disp.max()].mean(axis=0) - (base.rest.min(axis=0) + base.rest.max(axis=0)) / 2 \
                if disp.max() > 1e-4 else np.array([1.0, 0.0, -1.0])
            view = ("front" if w[2] < 0 else "rear") + " 3/4 " + ("left" if w[0] > 0 else "right")
            r, c = 2 * (i // cols), i % cols
            sh.paste(render(base, view, cell, scale, centre, title=f"model {m.model} - {view}"), (c * cell[0], 30 + r * cell[1]))
            sh.paste(render(m, view, cell, scale, centre, title=f"car {m.car}: max {disp.max():.2f} m"),
                     (c * cell[0], 30 + (r + 1) * cell[1]))
        name = os.path.join(out, "sheet_all_cars.png")
        sh.save(name)
        lines.append(f"sheet: {name}")

    # What the load-time analysis found on every model: glass (cyan), body lamp faces (orange),
    # lit lamp overlays (yellow).
    if rest:
        models = [rest[k] for k in sorted(rest)]
        views = ["front 3/4 left", "rear 3/4 right"]
        sh = sheet(2, len(models), cell, "Model analysis: glass (cyan), lamp lenses (orange), lit lamp faces "
                                         "(yellow), body (grey)")
        for i, m in enumerate(models):
            f = m.faces
            col = np.tile(np.array([0.72, 0.72, 0.74]), (len(f), 1))
            col[((m.flags[f] & 1) != 0).all(axis=1)] = (0.2, 0.85, 0.95)
            col[(m.lamp[f] >= 0).all(axis=1) & (m.part == 0)] = (0.95, 0.55, 0.15)
            col[m.part == 1] = (1.0, 0.9, 0.2)
            m2 = Mesh.__new__(Mesh)
            m2.__dict__.update(m.__dict__)
            m2.color = col
            m2.flags = np.zeros_like(m.flags)
            m2.scuff = m2.crack = m2.dark = np.zeros(len(m.pos))
            centre = (m.rest.min(axis=0) + m.rest.max(axis=0)) / 2
            scale = 0.5 * min(cell) / np.linalg.norm(m.rest - centre, axis=1).max() * 1.05
            glass = int(((m.flags[f] & 1) != 0).all(axis=1).sum())
            lampf = int(((m.lamp[f] >= 0).all(axis=1) & (m.part == 0)).sum())
            for r, v in enumerate(views):
                sh.paste(render(m2, v, cell, scale, centre,
                                title=f"model {m.model}: {glass} glass, {lampf} lamp faces" if r == 0 else v),
                         (i * cell[0], 30 + r * cell[1]))
        name = os.path.join(out, "sheet_model_analysis.png")
        sh.save(name)
        lines.append(f"sheet: {name}")

    text = "\n".join(lines) + "\n"
    with open(os.path.join(out, "checks.txt"), "w") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
