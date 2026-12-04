"""Markdown table of the exported Rally tracks from the exporter's <name>_info.json files.

    python -I tools\\rally\\report.py work\\agent_rally\\scrm
"""

import glob
import json
import os
import sys

REGION = {
    "WALES": "UK (Wales)", "SWEDEN": "Sweden", "CHINA": "China", "CANADA": "Canada (Quebec)",
    "ITALY": "Italy (Tuscany-like)", "ARIZONA": "USA (Arizona)", "STADIUM": "indoor arena",
}


def main():
    rows = []
    for f in sorted(glob.glob(os.path.join(sys.argv[1], "*_info.json"))):
        d = json.load(open(f))
        surf = ", ".join("%s %.0f%%" % (n, p) for n, p in d["surfaces"] if p >= 1.0)
        rows.append("| MAP%d | %s | %s | %.1f km | %s | %.0f / %.0f m | %d x %d m | %.0f m | %d (%d halved) |" % (
            d["map"], d["name"].split("_", 1)[1].title(), REGION.get(d["name"].split("_", 1)[1], "?"),
            d["length_m"] / 1000.0, surf, d["road_width_median_m"], d["road_width_min_m"], d["extent_m"][0],
            d["extent_m"][1], d["height_range_m"][1] - d["height_range_m"][0], d["textures"],
            d["downscaled_textures"]))
    print("| Map | Track | Region | Lap | Surfaces along the line | Road width median / min | Extent | Climb | Textures |")
    print("|---|---|---|---|---|---|---|---|---|")
    print("\n".join(rows))


if __name__ == "__main__":
    main()
