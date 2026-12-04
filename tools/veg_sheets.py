r"""CPU preview sheets of the realistic vegetation of a track (no GPU), the same prototypes the
exporter writes (same seeds): one sheet per plant object with every variant (sprite | LOD0 front,
side, top | LOD1 front), and an overview of the track's species.

    python tools\veg_sheets.py work\extract OUT_DIR MAP1 [MAP2 ...] [--variants K] [--kind palm]
"""

import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

import export_track
import scrtrack
import trees
import veg_export
import veg_preview


def compose_overview(out, track, row_h=316, width=600):
    """Overview of a track from its per-object sheets: the first row (sprite | LOD0 front)."""
    files = sorted(f for f in os.listdir(out) if f.startswith(track + "_obj") and f.endswith(".png"))
    tiles = [Image.open(os.path.join(out, f)).crop((0, 0, width, row_h)) for f in files]
    if not tiles:
        return
    cols = 2
    rows_n = (len(tiles) + cols - 1) // cols
    ov = Image.new("RGB", (cols * width, rows_n * row_h), (30, 30, 30))
    for k, im in enumerate(tiles):
        ov.paste(im, ((k % cols) * width, (k // cols) * row_h))
    ov.save(os.path.join(out, "%s_overview.png" % track))


def main():
    args = [a for a in sys.argv[1:]]
    if "--overview" in args:  # rebuild the overviews from the existing sheets
        args.remove("--overview")
        for track in args[2:]:
            compose_overview(args[1], track)
        return
    K = None
    if "--variants" in args:
        k = args.index("--variants")
        K = int(args[k + 1])
        del args[k:k + 2]
    only_kind = None
    if "--kind" in args:
        k = args.index("--kind")
        only_kind = args[k + 1]
        del args[k:k + 2]
    extract, out = args[0], args[1]
    os.makedirs(out, exist_ok=True)
    for track in args[2:]:
        gfx = os.path.join(extract, track + "H")
        mats = export_track.Materials(open(os.path.join(gfx, track + ".MLB"), "rb").read(),
                                      export_track.load_palette(os.path.join(gfx, track + ".COL")))
        objects, inst = scrtrack.load_track(extract, track)
        counts = {}
        for i in inst:
            counts[i.obj] = counts.get(i.obj, 0) + 1
        overview = []
        for o in sorted(counts):
            blocks = objects[o].lods[0] if o < len(objects) else None
            if not blocks:
                continue
            kind = trees.classify(blocks, mats)
            if not kind or (only_kind and kind != only_kind):
                continue
            sp = trees.Sprite(blocks, mats)
            rows = []
            for v in range(K or veg_export.VARIANTS[kind]):
                t0 = time.time()
                lods = trees.build_species(blocks, mats, kind, seed=o * 101 + v, sprite=sp)
                name = "%s obj %d %s (%s, x%d placements) variant %d" % (track, o, blocks[0].name, kind, counts[o], v)
                rows.append(veg_preview.species_sheet(sp, lods, os.path.join(out, "_tmp.png"), title=name))
                print("%s: %.1f s" % (name, time.time() - t0))
                if v == 0:
                    overview.append((rows[-1].crop((0, 0, 600, rows[-1].height)), name))
            W = max(r.width for r in rows)
            sheet = Image.new("RGB", (W, sum(r.height for r in rows)))
            y = 0
            for r in rows:
                sheet.paste(r, (0, y))
                y += r.height
            sheet.save(os.path.join(out, "%s_obj%03d_%s_%s.png" % (track, o, kind, blocks[0].name)))
        if os.path.exists(os.path.join(out, "_tmp.png")):
            os.remove(os.path.join(out, "_tmp.png"))
        if overview and not only_kind:
            cols = 2
            w, h = overview[0][0].width, overview[0][0].height
            rows_n = (len(overview) + cols - 1) // cols
            ov = Image.new("RGB", (cols * w, rows_n * h), (30, 30, 30))
            for k, (im, _) in enumerate(overview):
                ov.paste(im, ((k % cols) * w, (k // cols) * h))
            ov.save(os.path.join(out, "%s_overview.png" % track))


if __name__ == "__main__":
    main()
