"""Screamer Rally text records (.DTR): the per-track TRACK_DATA list (fog depth, background
colour, smoke colours, tyre pressures, ROAD KINDS) and the game's car parameters.

Same token syntax as Screamer 1 (named lists ending in END_LIST, '*' comments, typed tokens
d int / f float / x hex / s string). The comment line before each ROAD KINDS row names the
surface (in Italian): e.g. 'Asfalto', 'Sterrato ghiaia', 'Neve piena'.

ROAD KINDS row: id, grip with slick / rain / snow tyres, 'sconn.' (bumpiness), smoke type,
smoke dispersion, two more values. The id is the value of field 15 of the .MMP road-piece
instances (verified on all seven tracks), so every road piece carries its surface.

    python -I tools\\rally\\rdtr.py MAPnDAT.DTR
"""

import sys

# English names of the Italian surface comments.
SURFACE_EN = {
    "asfalto": "asphalt", "asfalto rovinato": "broken asphalt", "asfalto con neve": "snowy asphalt",
    "erba": "grass", "erba bagnata": "wet grass", "erba sterrato": "grass / dirt", "erba asfalto": "grass / asphalt",
    "sterrato": "dirt", "sterrato ghiaia": "gravel", "ghiaia": "gravel", "lastricato": "cobbles",
    "neve piena": "deep snow", "terra": "earth", "terra gola": "gorge earth", "sabbia": "sand",
    "ponte legno": "wooden bridge",
}


def tokens(line):
    out = []
    for t in line.split():
        if t[0] == "d":
            out.append(int(t[1:]))
        elif t[0] == "f":
            out.append(float(t[1:]))
        elif t[0] == "x":
            out.append(int(t[1:], 16))
        elif t[0] == "s":
            out.append(t[1:])
    return out


def lists(text):
    """{name: [(comment before, [values]), ...]}"""
    out, cur, comment = {}, None, None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("*"):
            comment = line.lstrip("*").strip()
            continue
        if cur is None:
            cur = line.split()[0]
            out[cur] = []
            continue
        if line.startswith("END_LIST"):
            cur = None
            continue
        out[cur].append((comment, tokens(line)))
        comment = None
    return out


def road_kinds(text):
    """[(id, name, english, grip slick, grip rain, grip snow, bumpiness, smoke, dispersion)]"""
    rows = lists(text).get("TRACK_DATA", [])
    out = []
    for comment, vals in rows:
        if len(vals) >= 7 and isinstance(vals[1], float) and comment and not comment.startswith("-"):
            name = comment.strip()
            if vals[0] < 0 or name.lower() == "void":
                continue
            out.append((vals[0], name, SURFACE_EN.get(name.lower(), name.lower()), vals[1], vals[2], vals[3],
                        vals[4], vals[5], vals[6]))
    return out


def track_data(text):
    rows = lists(text).get("TRACK_DATA", [])
    d = {}
    for comment, vals in rows:
        c = (comment or "").lower()
        if c.startswith("profondita"):
            d["fog_depth"] = vals[0]
        elif c.startswith("background (rgb)"):
            d["background_rgb"] = tuple(vals[:3])
        elif c.startswith("tyre pressure"):
            d["tyre_pressure"] = tuple(vals[:3])
    return d


def main():
    text = open(sys.argv[1], "r", encoding="latin-1").read()
    print(track_data(text))
    for row in road_kinds(text):
        print("  id %3d %-18s %-16s slick %.2f rain %.2f snow %.2f bump %d smoke %d disp %d" % row)


if __name__ == "__main__":
    main()
