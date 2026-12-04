"""Region skies: a procedural panorama in the .scrm sky layout (512 x 256, wrapping twice round
the horizon; row 236 = horizon, row 0 = 35 deg up; rows below 236 = the haze under the horizon),
the fog colour (the horizon haze) and the zenith colour, painted per region so the light of the
leg matches it (England's overcast does not read as India).

Clouds are periodic fBm shaped by a coverage threshold, flattened towards the horizon, lit from
one side; distant haze brightens the horizon. All values are sRGB 0..255."""

import numpy as np

from . import noise as nz

PRESETS = {
    # zenith, upper, horizon, haze under the horizon, cloud colour, cloud shadow, coverage, softness
    "savanna": dict(top=(70, 120, 190), upper=(105, 155, 215), horizon=(215, 205, 180), below=(190, 170, 130),
                    cloud=(250, 246, 238), shade=(170, 165, 170), cover=0.38, soft=0.10, scale=5.0, flat=2.2),
    "sahel": dict(top=(95, 140, 195), upper=(140, 170, 205), horizon=(225, 205, 170), below=(205, 175, 130),
                  cloud=(245, 238, 225), shade=(190, 175, 160), cover=0.18, soft=0.15, scale=4.0, flat=3.0),
    "equatorial": dict(top=(80, 125, 180), upper=(130, 165, 200), horizon=(205, 215, 210), below=(120, 140, 110),
                       cloud=(250, 250, 250), shade=(160, 165, 175), cover=0.55, soft=0.12, scale=4.0, flat=1.8),
    "india": dict(top=(95, 145, 200), upper=(150, 180, 210), horizon=(225, 215, 195), below=(190, 175, 145),
                  cloud=(248, 244, 236), shade=(185, 180, 180), cover=0.25, soft=0.18, scale=4.0, flat=2.8),
    "russia": dict(top=(85, 130, 190), upper=(130, 165, 210), horizon=(200, 210, 215), below=(150, 160, 130),
                   cloud=(252, 252, 252), shade=(160, 168, 182), cover=0.48, soft=0.08, scale=5.0, flat=2.0),
    "winter": dict(top=(150, 165, 185), upper=(185, 195, 208), horizon=(222, 226, 232), below=(220, 224, 230),
                   cloud=(236, 238, 242), shade=(180, 186, 196), cover=0.75, soft=0.25, scale=3.0, flat=2.5),
    "italy": dict(top=(40, 100, 185), upper=(80, 140, 215), horizon=(195, 215, 230), below=(120, 150, 170),
                  cloud=(252, 252, 252), shade=(185, 195, 210), cover=0.16, soft=0.10, scale=5.0, flat=2.6),
    "andes": dict(top=(30, 80, 170), upper=(70, 125, 205), horizon=(190, 205, 225), below=(150, 145, 130),
                  cloud=(252, 252, 252), shade=(175, 185, 205), cover=0.22, soft=0.08, scale=5.0, flat=2.2),
    "prairie": dict(top=(60, 115, 195), upper=(110, 160, 220), horizon=(215, 220, 220), below=(185, 175, 130),
                    cloud=(252, 252, 252), shade=(160, 168, 185), cover=0.40, soft=0.08, scale=6.0, flat=2.4),
    "china": dict(top=(110, 145, 180), upper=(160, 180, 200), horizon=(210, 215, 212), below=(140, 155, 135),
                  cloud=(240, 242, 242), shade=(175, 180, 186), cover=0.45, soft=0.25, scale=4.0, flat=2.2),
}

REGION_SKY = {
    "savanna": "savanna", "sahel": "sahel", "equatorial": "equatorial", "amazon_edge": "equatorial",
    "russia_steppe": "russia", "russia_taiga": "russia", "russia_winter": "winter",
    "india_plains": "india", "india_hills": "india", "rajasthan": "sahel",
    "southern_italy": "italy", "mediterranean": "italy", "andes": "andes", "atacama": "andes",
    "patagonia": "russia", "usa_prairie": "prairie", "usa_southwest": "sahel", "usa_appalachia": "prairie",
    "china": "china",
}


def paint(region, seed=0):
    """(rows (256, 512, 4) uint8, fog rgb 0..1, zenith rgb 0..1) for a region."""
    p = PRESETS[REGION_SKY.get(region, "russia")]
    W, H = 512, 256
    hz = 236
    y = np.arange(H, dtype=np.float32)[:, None]
    t = np.clip((hz - y) / hz, 0, 1)                      # 0 at the horizon, 1 at the top row
    top, upper, horizon = (np.array(p[k], np.float32) for k in ("top", "upper", "horizon"))
    grad = horizon * (1 - t[..., None] ** 0.45) + upper * (t[..., None] ** 0.45)
    grad = grad * (1 - t[..., None] ** 2.5) + top * (t[..., None] ** 2.5)
    img = np.broadcast_to(grad, (H, W, 3)).copy()
    # clouds: periodic noise, stretched horizontally towards the horizon
    f = nz.fbm(512, p["scale"], 5, 0.55, seed + 11)[:H, :W]
    g = nz.fbm(512, p["scale"] * 2.5, 4, 0.5, seed + 12)[:H, :W]
    # perspective: features squashed vertically near the horizon by resampling rows
    rows = (hz * (1 - (1 - np.clip(y[:, 0] / hz, 0, 1)) ** p["flat"])).astype(int)
    rows = np.clip(rows, 0, H - 1)
    f, g = f[rows], g[rows]
    dens = nz.smoothstep(1.0 - 2.0 * p["cover"], 1.0 - 2.0 * p["cover"] + 0.6 + p["soft"], f * 0.8 + g * 0.35)
    dens *= nz.smoothstep(0.0, 0.08, t)                   # no clouds under the horizon line
    lit = np.clip(0.5 + 0.9 * (f - np.roll(f, 3, axis=1)), 0, 1)[..., None]
    ccol = np.array(p["shade"], np.float32) * (1 - lit) + np.array(p["cloud"], np.float32) * lit
    # far clouds fade into the haze
    fade = (0.35 + 0.65 * nz.smoothstep(0.0, 0.35, t))[..., None]
    img = img * (1 - dens[..., None] * fade) + ccol * dens[..., None] * fade
    # under the horizon: haze over distant land
    below = np.array(p["below"], np.float32)
    k = np.clip((y - hz) / (H - hz), 0, 1)[..., None]
    img = np.where((y > hz)[..., None], horizon * (1 - k) * 0.6 + below * (0.4 + 0.6 * k), img)
    img = np.clip(img, 0, 255)
    out = np.concatenate([img, np.full((H, W, 1), 255.0)], -1).astype(np.uint8)
    fog = tuple(np.array(p["horizon"]) / 255.0 * 0.95)
    zen = tuple(np.array(p["top"]) / 255.0)
    return out, fog, zen
