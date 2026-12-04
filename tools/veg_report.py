r"""Per-track vegetation statistics (CPU only): triangle totals old vs new from the exporter's
<track>_veg_stats.json, and the engine's own headless check (--check-veg: no window, no device)
for the per-frame counts, grass and the suggested shot times. Prints a Markdown table.

    python tools\veg_report.py EXE DIR [MAP1 ...]
"""

import json
import os
import re
import subprocess
import sys


def check(exe, scrm):
    r = subprocess.run([exe, "--track", scrm, "--check-veg", "--width", "3840", "--height", "1600"],
                       capture_output=True, text=True)
    return [l for l in r.stdout.splitlines() if "check-veg" in l], r.returncode


def num(pattern, text, cast=float, default=None):
    m = re.search(pattern, text)
    return cast(m.group(1)) if m else default


def main():
    exe, d = sys.argv[1], sys.argv[2]
    tracks = sys.argv[3:] or ["MAP%d" % k for k in range(1, 7)]
    rows, shots, grass = [], [], []
    for t in tracks:
        js = os.path.join(d, t + "_veg_stats.json")
        scrm = os.path.join(d, t + ".scrm")
        if not os.path.exists(js) or not os.path.exists(scrm):
            continue
        st = json.load(open(js))
        lines, rc = check(exe, scrm)
        text = "\n".join(lines)
        track_only = st["track_tris_without_plants"]
        classic = st["classic_tris"]
        mean = num(r"trees (\d+) triangles mean", text)
        mx = num(r"triangles mean, (\d+) max", text, int)
        lod0 = num(r"plants visible, ([\d.]+) at LOD0", text)
        rows.append((t, st["placements"], st["prototypes"], track_only, classic, st["unique_lod0"], st["unique_lod1"],
                     st["instanced_lod0"], st["instanced_lod1"], mean, mx, lod0, "OK" if rc == 0 else "FAIL"))
        gtiles = num(r"grass ([\d.]+) tiles mean", text)
        gcl = num(r"tiles mean \(\d+ max, cap \d+\), ([\d.]+) clusters mean", text)
        gclmax = num(r"clusters mean \((\d+) max", text, int)
        gtri = num(r"<= ([\d.]+) blade triangles mean", text)
        gtrimax = num(r"blade triangles mean \(([\d.]+) max\)", text)
        masked = num(r"cells under the road or other ground \(([\d.]+) %\)", text)
        grass.append((t, st["grass_triangles"], st["grass_area_m2"], masked, gtiles, gcl, gclmax, gtri, gtrimax))
        for l in lines:
            if "shots" in l:
                shots.append((t, l.split("check-veg: ")[1]))
        probs = st.get("mesh_problems", [])
        if probs:
            print("%s mesh checks: %d notes, e.g. %s" % (t, len(probs), "; ".join(probs[:3])))
    print()
    print("| track | plants | prototypes | track w/o plants | classic plants | unique LOD0 / LOD1 | instanced LOD0 | "
          "instanced LOD1 (RT) | drawn per frame mean / max | LOD0 plants / frame | check |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        print("| %s | %d | %d | %d | %d | %d / %d | %d | %d | %.0f / %d | %.1f | %s |" % r)
    print()
    print("| track | grass triangles | grass area m2 | masked cells % | tiles / frame | clusters / frame mean (max) | "
          "blade triangles / frame mean (max) |")
    print("|---|---|---|---|---|---|---|")
    for g in grass:
        print("| %s | %d | %.0f | %.1f | %.0f | %.0f (%d) | %.0f (%.0f) |" % g)
    print()
    for t, s in shots:
        print("- %s %s" % (t, s))


if __name__ == "__main__":
    main()
