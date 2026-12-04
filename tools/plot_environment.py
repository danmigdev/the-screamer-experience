"""CPU previews of the time-of-day / weather curves written by `OpenScreamerRTX --env-dump FILE.csv`.

    python tools/plot_environment.py work/agent_lighting/envdump/MAP1_env.csv [--out DIR]

Writes these PNGs next to the CSV (or into --out):
  <name>_curves.png      sun elevation, lighting blend, light on sunlit ground, lamp light,
                         fog density, wind speed over 24 h, one panel each, a line per weather
  <name>_strips.png      colour strips over 24 h per weather: sky (a mid-blue panorama texel
                         with the tint, glow and fog over it), fog colour, a grey asphalt
                         texel under the light (dry, and wet for rain)
  <name>_transition.png  rain, fog, clouds and wetness through the weather sequence of
                         <name>_transition.csv (wetting in rain, drying afterwards)
  <name>_sky.png         sun and moon elevation, star / moon / analytic-sky visibility over 24 h
  <name>_moon.png        moon over a month (<name>_moon.csv): lit fraction, rise and set hours
  <name>_dynamic.png     a dynamic-weather race (<name>_dynamic.csv): amounts, wetness, states
  <name>_horizon.png     open horizon by azimuth (<name>_horizon.csv) with sunrise / sunset
Only reads the CSV; nothing derived from game data is written besides the plots.
"""
import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

WEATHERS = ["clear", "cloudy", "overcast", "rain", "fog"]
# Categorical slots of the reference palette, fixed order by weather.
COLORS = {"clear": "#2a78d6", "overcast": "#eb6834", "rain": "#1baf7a", "fog": "#eda100", "cloudy": "#e87ba4"}
SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"


def load(path):
    rows = list(csv.DictReader(open(path, newline="")))
    out = {}
    for r in rows:
        out.setdefault(r["weather"], []).append({k: num(v) for k, v in r.items()})
    return out


def num(v):
    try:
        return float(v)
    except ValueError:
        return v


def style(ax, title, ylabel):
    ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.set_ylabel(ylabel, fontsize=8, color=INK2)
    ax.tick_params(colors=INK2, labelsize=8)
    ax.grid(True, color=GRID, linewidth=0.6)
    for s in ax.spines.values():
        s.set_color(GRID)
    ax.set_xlim(0, 24)
    ax.set_xticks(range(0, 25, 3))


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def ground_light(r):
    """Light multiplier on an up-facing, sunlit surface (the shader's lit-model blend)."""
    ndl = r["sun_y"]
    lit = np.array([r["amb_r"], r["amb_g"], r["amb_b"]]) + np.array([r["sun_r"], r["sun_g"], r["sun_b"]]) * smoothstep(0, 0.25, ndl)
    return 1.0 + (lit - 1.0) * r["light_blend"]


def curves(data, out, name):
    fig, axes = plt.subplots(3, 2, figsize=(12, 10), facecolor=SURFACE)
    panels = [
        ("Sun elevation (degrees)", "deg", lambda r: r["sun_elev"]),
        ("Lighting blend (0 original, 1 lit model)", "blend", lambda r: r["light_blend"]),
        ("Light on sunlit ground (luma, 1 = original)", "luma", lambda r: float(np.dot(ground_light(r), [0.3, 0.59, 0.11]))),
        ("Lamp light cast (0 day, 1 night)", "level", lambda r: r["lamp_light"]),
        ("Fog density (1/m, log)", "1/m", lambda r: r["fog_density"]),
        ("Wind speed (m/s, steady state)", "m/s", lambda r: r["wind_speed"]),
    ]
    for ax, (title, ylabel, f) in zip(axes.flat, panels):
        style(ax, title, ylabel)
        for w in WEATHERS:
            if w not in data:
                continue
            h = [r["hour"] for r in data[w]]
            ax.plot(h, [f(r) for r in data[w]], color=COLORS[w], linewidth=2, label=w)
        if "log" in title:
            ax.set_yscale("log")
        if "elevation" in title:
            for y, lab in [(15, "15: lit model starts"), (0, "horizon"), (-4, "-4: moon takes over"), (-16, "-16: full night")]:
                ax.axhline(y, color=INK2, linewidth=0.6, linestyle=":")
                ax.text(23.8, y, lab, ha="right", va="bottom", fontsize=7, color=INK2)
    axes.flat[1].legend(fontsize=8, frameon=False, loc="lower left")
    for ax in axes[-1]:
        ax.set_xlabel("hour", fontsize=8, color=INK2)
    fig.suptitle(f"{name}: environment over 24 h (steady weather)", x=0.01, ha="left", color=INK)
    fig.tight_layout()
    p = out / f"{name}_curves.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    return p


def strips(data, out, name):
    sky_texel = np.array([0.35, 0.55, 0.85])  # a mid-blue panorama texel
    asphalt = np.array([0.36, 0.36, 0.38])
    rows = []
    for w in WEATHERS:
        if w not in data:
            continue
        sky, fog, road, wet = [], [], [], []
        for r in data[w]:
            tint = np.array([r["tint_r"], r["tint_g"], r["tint_b"]])
            glow = np.array([r["glow_r"], r["glow_g"], r["glow_b"]])
            fogc = np.array([r["fog_r"], r["fog_g"], r["fog_b"]])
            s = sky_texel * tint
            s = s + (np.dot(s, [0.3, 0.59, 0.11]) - s) * r.get("sky_grey", 0.0)  # clouds: a grey sky
            s = s + glow * np.exp(-0.3 * 5.0) * 0.8  # 17 degrees up, half towards the sun
            s = s + (fogc - s) * r["sky_fog"] * 0.7
            sky.append(s)
            fog.append(fogc)
            g = asphalt * ground_light(r)
            road.append(g)
            wet.append(g * (1 - 0.4 * r["wetness"]))
        rows.append((f"{w}: sky", sky))
        rows.append((f"{w}: fog colour", fog))
        rows.append((f"{w}: asphalt, sunlit", road))
        if w == "rain":
            rows.append(("rain: asphalt, wet", wet))
    img = np.clip(np.array([np.array(v) for _, v in rows]), 0, 1)
    fig, ax = plt.subplots(figsize=(12, 0.45 * len(rows) + 1.2), facecolor=SURFACE)
    ax.imshow(img, aspect="auto", interpolation="nearest", extent=[0, 24, len(rows), 0])
    ax.set_yticks(np.arange(len(rows)) + 0.5)
    ax.set_yticklabels([n for n, _ in rows], fontsize=8, color=INK)
    ax.set_xticks(range(0, 25, 3))
    ax.tick_params(colors=INK2, labelsize=8)
    for y in range(1, len(rows)):
        ax.axhline(y, color=SURFACE, linewidth=2)
    ax.set_xlabel("hour", fontsize=8, color=INK2)
    ax.set_title(f"{name}: colours over 24 h (sRGB values as the shader outputs them)", loc="left", fontsize=10, color=INK)
    fig.tight_layout()
    p = out / f"{name}_strips.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    return p


def transition(path, out, name):
    rows = list(csv.DictReader(open(path, newline="")))
    t = np.array([float(r["t"]) for r in rows])
    fig, ax = plt.subplots(figsize=(12, 4.2), facecolor=SURFACE)
    style(ax, f"{name}: weather sequence (clear, rain, fog, overcast, clear)", "amount 0..1")
    ax.set_xlim(0, t[-1])
    ax.set_xticks(np.arange(0, t[-1] + 1, 120))
    series = [("rain", "rain", COLORS["rain"], "-"), ("fog", "fog", COLORS["fog"], "-"),
              ("overcast", "clouds", COLORS["overcast"], "-"), ("wetness", "road wetness", COLORS["clear"], "-")]
    for key, lab, col, ls in series:
        y = np.array([float(r[key]) for r in rows])
        ax.plot(t, y, color=col, linewidth=2, linestyle=ls, label=lab)
    # Phase boundaries.
    last = None
    for r in rows:
        if r["weather"] != last:
            x = float(r["t"])
            ax.axvline(x, color=INK2, linewidth=0.6, linestyle=":")
            ax.text(x + 4, 1.04, r["weather"], fontsize=7, color=INK2)
            last = r["weather"]
    ax.set_ylim(-0.02, 1.12)
    ax.set_xlabel("seconds", fontsize=8, color=INK2)
    ax.legend(fontsize=8, frameon=False, loc="center right")
    fig.tight_layout()
    p = out / f"{name}_transition.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    return p


def sky(data, out, name):
    fig, axes = plt.subplots(2, 1, figsize=(12, 7.5), facecolor=SURFACE)
    c = data["clear"]
    h = [r["hour"] for r in c]
    ax = axes[0]
    style(ax, "Sun and moon elevation (degrees)", "deg")
    ax.plot(h, [r["sun_elev"] for r in c], color=COLORS["clear"], linewidth=2, label="sun")
    ax.plot(h, [r["moon_elev"] for r in c], color="#6250d6", linewidth=2, label="moon")
    ax.axhline(0, color=INK2, linewidth=0.6, linestyle=":")
    ax.legend(fontsize=8, frameon=False, loc="lower left")
    ax = axes[1]
    style(ax, "Visibility (0..1)", "0..1")
    ax.plot(h, [r["stars"] for r in c], color="#0b0b0b", linewidth=2, label="stars, clear")
    if "cloudy" in data:
        ax.plot(h, [r["stars"] for r in data["cloudy"]], color=COLORS["cloudy"], linewidth=2, label="stars, cloudy")
    ax.plot(h, [r["moon"] for r in c], color="#6250d6", linewidth=2, label="moon disc, clear")
    ax.plot(h, [r["sky_model"] for r in c], color=COLORS["overcast"], linewidth=2, label="analytic sky weight")
    ax.plot(h, [min(1.0, r["sun_disc"] / 4.0) for r in c], color=COLORS["fog"], linewidth=2, label="sun disc / 4")
    ax.legend(fontsize=8, frameon=False, loc="upper center", ncol=5)
    ax.set_xlabel("hour", fontsize=8, color=INK2)
    lit = c[len(c) // 2]["moon_lit"]
    fig.suptitle(f"{name}: sky bodies over 24 h (moon lit {lit:.2f})", x=0.01, ha="left", color=INK)
    fig.tight_layout()
    p = out / f"{name}_sky.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    return p


def moon(path, out, name):
    rows = [{k: num(v) for k, v in r.items()} for r in csv.DictReader(open(path, newline=""))]
    d = [r["day"] for r in rows]
    fig, axes = plt.subplots(2, 1, figsize=(12, 6.5), facecolor=SURFACE)
    ax = axes[0]
    style(ax, "Moon lit fraction", "0..1")
    ax.set_xlim(0, 30)
    ax.set_xticks(range(0, 31, 5))
    ax.plot(d, [r["lit"] for r in rows], color="#6250d6", linewidth=2)
    ax = axes[1]
    style(ax, "Moonrise and moonset (hour of the day)", "hour")
    ax.set_xlim(0, 30)
    ax.set_xticks(range(0, 31, 5))
    ax.set_ylim(0, 24)
    ax.set_yticks(range(0, 25, 6))
    ax.plot(d, [r["moonrise"] if r["moonrise"] >= 0 else np.nan for r in rows], "o", color=COLORS["overcast"],
            markersize=5, label="rise")
    ax.plot(d, [r["moonset"] if r["moonset"] >= 0 else np.nan for r in rows], "o", color=COLORS["clear"], markersize=5,
            label="set")
    ax.legend(fontsize=8, frameon=False)
    ax.set_xlabel("day", fontsize=8, color=INK2)
    fig.suptitle(f"{name}: the moon over a month", x=0.01, ha="left", color=INK)
    fig.tight_layout()
    p = out / f"{name}_moon.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    return p


def dynamic(path, out, name):
    rows = [{k: num(v) for k, v in r.items()} for r in csv.DictReader(open(path, newline=""))]
    t = np.array([r["t"] for r in rows]) / 60.0
    fig, axes = plt.subplots(2, 1, figsize=(12, 6.5), facecolor=SURFACE, gridspec_kw={"height_ratios": [3, 1]})
    ax = axes[0]
    style(ax, "Dynamic weather: amounts and road wetness", "0..1")
    ax.set_xlim(0, t[-1])
    ax.set_xticks(np.arange(0, t[-1] + 1, 10))
    for key, lab, col in [("rain", "rain", COLORS["rain"]), ("fog", "fog", COLORS["fog"]),
                          ("clouds", "clouds", COLORS["overcast"]), ("wetness", "road wetness", COLORS["clear"])]:
        ax.plot(t, [r[key] for r in rows], color=col, linewidth=2, label=lab)
    ax.set_ylim(-0.02, 1.05)
    ax.legend(fontsize=8, frameon=False, loc="upper right", ncol=4)
    ax = axes[1]
    style(ax, "State (and the hour of the sky)", "")
    ax.set_xlim(0, t[-1])
    ax.set_xticks(np.arange(0, t[-1] + 1, 10))
    states = ["clear", "cloudy", "overcast", "rain", "fog"]
    y = [states.index(r["state"]) for r in rows]
    ax.scatter(t, y, c=[COLORS[r["state"]] for r in rows], s=4)
    ax.set_yticks(range(5))
    ax.set_yticklabels(states, fontsize=7)
    for k in range(0, len(rows), 600):
        ax.text(t[k], 4.6, f"{rows[k]['hour']:.0f} h", fontsize=7, color=INK2)
    ax.set_ylim(-0.5, 5.2)
    ax.set_xlabel("race minutes (one sky day per hour)", fontsize=8, color=INK2)
    fig.suptitle(f"{name}: dynamic weather over a 2 h race from dawn", x=0.01, ha="left", color=INK)
    fig.tight_layout()
    p = out / f"{name}_dynamic.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    return p


def horizon(path, data, out, name):
    rows = [{k: num(v) for k, v in r.items()} for r in csv.DictReader(open(path, newline=""))]
    az = [r["azimuth"] for r in rows]
    fig, ax = plt.subplots(figsize=(12, 4.2), facecolor=SURFACE)
    style(ax, "Open horizon by azimuth: share of the lap where a sun at 10 degrees is visible", "share")
    ax.set_xlim(0, 360)
    ax.set_xticks(range(0, 361, 30))
    ax.plot(az, [r["open10"] for r in rows], color=COLORS["clear"], linewidth=2, label="visible")
    ax.plot(az, [r["ahead10"] for r in rows], color=COLORS["overcast"], linewidth=2, label="visible and ahead")
    c = data["clear"]
    for i in range(1, len(c)):
        a, b = c[i - 1], c[i]
        for thr, lab in [(-0.833, None)]:
            if (a["sun_elev"] - thr) * (b["sun_elev"] - thr) < 0:
                azd = (np.degrees(np.arctan2(b["sun_x"], b["sun_z"])) + 360.0) % 360.0
                kind = "sunrise" if b["sun_elev"] > a["sun_elev"] else "sunset"
                ax.axvline(azd, color=INK2, linewidth=0.8, linestyle="--")
                ax.text(azd + 2, ax.get_ylim()[1] * 0.92, kind, fontsize=8, color=INK2)
    ax.set_xlabel("azimuth (degrees from +Z towards +X)", fontsize=8, color=INK2)
    ax.legend(fontsize=8, frameon=False, loc="upper right")
    fig.tight_layout()
    p = out / f"{name}_horizon.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    out = a.out or a.csv.parent
    out.mkdir(parents=True, exist_ok=True)
    name = a.csv.stem.replace("_env", "")
    data = load(a.csv)
    print(curves(data, out, name))
    print(strips(data, out, name))
    tr = a.csv.with_name(a.csv.stem + "_transition.csv")
    if tr.exists():
        print(transition(tr, out, name))
    if "moon_elev" in data["clear"][0]:
        print(sky(data, out, name))
    for suffix, fn in [("_moon", moon), ("_dynamic", dynamic)]:
        f = a.csv.with_name(a.csv.stem + suffix + ".csv")
        if f.exists():
            print(fn(f, out, name))
    f = a.csv.with_name(a.csv.stem + "_horizon.csv")
    if f.exists():
        print(horizon(f, data, out, name))


if __name__ == "__main__":
    main()
