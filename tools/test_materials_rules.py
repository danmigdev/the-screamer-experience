"""The rules that refine the HD pack's material classes (tools/hd_materials.py refine and structure), their use by the
street lamps (tools/street_lamps.py material_classes), and the materials named by index for the remaster's own classes
and glazing choices (tools/hd_materials.py, tools/glass_textures.py). Every texture, usage and value here is invented; no original game
file is needed."""

from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np

import glass_textures
import hd_materials as hm
import street_lamps



def noise(seed, shape, sigma):
    """Invented noise, the same for every run and every order of the tests."""
    return np.random.default_rng(seed).normal(0, sigma, shape)


def rgba(rgb, alpha=None):
    """HxWx3 0..255 colours (and an optional coverage mask) -> RGBA uint8."""
    rgb = np.clip(np.asarray(rgb, np.float64), 0, 255).astype(np.uint8)
    a = np.full(rgb.shape[:2], 255, np.uint8) if alpha is None else np.where(alpha, 255, 0).astype(np.uint8)
    return np.dstack([rgb, a])


def grey(lum):
    lum = np.asarray(lum, np.float64)
    return np.dstack([lum, lum, lum])


def smooth(a, r):
    return hm.box_wrap(a.astype(np.float32), r).astype(np.float64)


def usage(**kw):
    u = dict(hm.DEFAULT_USAGE)
    u.update(kw)
    return u


# Invented textures -------------------------------------------------------------------------------------------------

def planks(h=96, w=192):
    """Grey boards along x: a seam every 12 rows, a wavy grain inside each board."""
    y, x = np.mgrid[0:h, 0:w]
    grain = 18 * np.sin(0.9 * y + 2.5 * np.sin(x / 9.0) + 0.6 * np.sin(x / 3.1 + y))
    lum = 120 + grain + noise(1, (h, w), 6)
    lum[y % 12 == 0] -= 45
    return grey(lum)


def rock(h=80, w=80, tint=(1.0, 1.04, 0.95)):
    """Dull grey-green blotches of every size, no direction."""
    lum = 100 + 1.4 * (smooth(noise(2, (h, w), 30), 1) + smooth(noise(3, (h, w), 40), 3))
    return grey(lum) * np.array(tint)


def facade(h=64, w=64, wall=(150, 140, 130), window=(25, 25, 30)):
    """A plain wall with a regular grid of dark windows."""
    img = np.zeros((h, w, 3)) + wall
    for y0 in range(4, h - 6, 10):
        for x0 in range(4, w - 5, 9):
            img[y0:y0 + 5, x0:x0 + 4] = window
    return img


def grate(h=32, w=96):
    """Grey bars on a see-through background: (rgb, coverage)."""
    y, x = np.mgrid[0:h, 0:w]
    bars = (x % 6 < 2) | (y % 8 < 2)
    lum = 90 + 25 * ((x // 6) % 2) + noise(4, (h, w), 4)
    return grey(lum), bars


class StructureMeasures(unittest.TestCase):
    def measures(self, rgb, alpha=None):
        f = hm.features(rgba(rgb, alpha), alpha is not None)
        return f

    def test_straight_lines_run_along_the_axes(self):
        f = self.measures(facade())
        self.assertGreater(f["axis"], 0.9)
        self.assertGreater(f["axisbins"], 0.8)
        self.assertLess(f["orient_ent"], 0.6)

    def test_irregular_texels_point_every_way(self):
        f = self.measures(rock())
        self.assertLess(f["axis"], 0.7)
        self.assertGreater(f["orient_ent"], 0.85)

    def test_repeated_dark_openings(self):
        self.assertGreater(self.measures(facade())["rect_dark"], 0.1)
        self.assertLess(self.measures(rock())["rect_dark"], 0.02)

    def test_flat_texture(self):
        f = self.measures(np.full((16, 16, 3), 128.0))
        self.assertEqual((f["axis"], f["orient_ent"], f["axisbins"], f["rect_dark"]), (1.0, 0.0, 1.0, 0.0))


class Refine(unittest.TestCase):
    """Each rule on an invented texture and usage, and the cases it must leave alone."""

    def cls(self, rgb, alpha=None, base=None, **kw):
        tested = alpha is not None
        u = usage(alpha=tested, **kw)
        f = hm.features(rgba(rgb, alpha), tested)
        return hm.refine(f, u, hm.classify(f, u) if base is None else base)

    def test_grey_planks_are_wood(self):
        self.assertEqual(self.cls(planks(), base=hm.CONCRETE), hm.WOOD)
        self.assertEqual(self.cls(np.transpose(planks(), (1, 0, 2)), base=hm.CONCRETE), hm.WOOD)

    def test_planks_on_a_floor_or_a_trim_strip_stay(self):
        self.assertEqual(self.cls(planks(), base=hm.CONCRETE, wall=0.2, floor=0.8), hm.CONCRETE)
        self.assertEqual(self.cls(planks(32, 192), base=hm.CONCRETE), hm.CONCRETE)  # under PANEL texels high
        tinted = planks() * np.array([1.0, 0.8, 0.55])                              # brown: not grey timber
        self.assertNotEqual(self.cls(tinted, base=hm.CONCRETE), hm.WOOD)

    def test_rock_is_stone(self):
        self.assertEqual(self.cls(rock(), base=hm.CONCRETE), hm.BRICK)

    def test_rock_overhead_or_saturated_stays(self):
        self.assertEqual(self.cls(rock(), base=hm.CONCRETE, wall=0.0, ceil=1.0), hm.CONCRETE)
        self.assertEqual(self.cls(rock(tint=(1.6, 0.9, 0.3)), base=hm.CONCRETE), hm.CONCRETE)

    def test_large_rock_face(self):
        y, x = np.mgrid[0:96, 0:96]
        strata = 110 + 40 * np.sin(y / 3.0 + 0.8 * np.sin(x / 7.0)) + smooth(noise(5, (96, 96), 30), 2)
        self.assertEqual(self.cls(grey(strata), base=hm.CONCRETE, area=4000.0, texels_per_m2=10.0), hm.BRICK)
        self.assertEqual(self.cls(grey(strata), base=hm.CONCRETE, area=400.0, texels_per_m2=10.0), hm.CONCRETE)

    def test_stone_wall_with_a_cut_out_top(self):
        stone, cover = rock(80, 80), np.ones((80, 80), bool)
        cover[:6, ::8] = False
        cover[:6, 1::8] = False
        self.assertEqual(self.cls(stone, cover, base=hm.SIGN, area=900.0, texels_per_m2=12.0), hm.BRICK)
        self.assertEqual(self.cls(stone, cover, base=hm.SIGN, area=900.0, texels_per_m2=400.0), hm.SIGN)

    def test_building_with_dark_openings(self):
        self.assertEqual(self.cls(facade(), base=hm.CONCRETE, area=2000.0, texels_per_m2=8.0), hm.FACADE)

    def test_fine_texels_or_a_small_area_are_not_a_building(self):
        self.assertEqual(self.cls(facade(), base=hm.CONCRETE, area=2000.0, texels_per_m2=200.0), hm.CONCRETE)
        self.assertEqual(self.cls(facade(), base=hm.CONCRETE, area=100.0, texels_per_m2=8.0), hm.CONCRETE)

    def test_a_colourful_picture_is_not_a_building(self):
        img = facade()
        img[::2, ::3] = (220, 40, 40)
        img[1::2, 1::3] = (40, 200, 60)
        img[::3, 2::3] = (240, 220, 30)
        self.assertEqual(self.cls(img, base=hm.SIGN, area=2000.0, texels_per_m2=8.0), hm.SIGN)

    def test_brown_panels_are_built(self):
        img = np.zeros((64, 64, 3)) + (150, 95, 50)
        img[::16, :] = (60, 35, 20)
        img[:, ::16] = (60, 35, 20)
        img[20:26, 30:34] = (255, 240, 200)   # a lamp
        self.assertEqual(self.cls(img, base=hm.BRICK), hm.CONCRETE)
        self.assertEqual(self.cls(rock(tint=(1.3, 0.85, 0.5)), base=hm.BRICK), hm.BRICK)  # brown rock stays

    def test_a_board_read_as_a_facade_is_a_sign(self):
        self.assertEqual(self.cls(facade(), base=hm.FACADE, area=60.0, texels_per_m2=300.0), hm.SIGN)
        self.assertEqual(self.cls(facade(), base=hm.FACADE, area=3000.0, texels_per_m2=300.0), hm.FACADE)
        self.assertEqual(self.cls(facade(), base=hm.FACADE, area=60.0, texels_per_m2=10.0), hm.FACADE)

    def test_banner(self):
        img = np.zeros((24, 160, 3)) + (20, 20, 120)     # white letters on a deep blue strip
        for x0 in range(4, 154, 8):
            img[5:19, x0:x0 + 6] = (250, 250, 250)
            img[8:16, x0 + 2:x0 + 4] = (20, 20, 120)
        self.assertEqual(self.cls(img, base=hm.OTHER), hm.SIGN)
        self.assertEqual(self.cls(img, base=hm.FACADE), hm.SIGN)
        self.assertEqual(self.cls(np.transpose(img, (1, 0, 2)), base=hm.OTHER), hm.OTHER)  # upright strip

    def test_grey_picture_is_a_sign(self):
        img = np.full((48, 48, 3), 245.0)                  # grey blocks on white: a poster
        for x0, top, shade in ((2, 20, 60), (12, 8, 110), (22, 26, 30), (32, 14, 90), (40, 30, 20)):
            img[top:46, x0:x0 + 8] = shade
        self.assertEqual(self.cls(img, base=hm.CONCRETE, area=60.0, texels_per_m2=120.0), hm.SIGN)
        self.assertEqual(self.cls(img, base=hm.CONCRETE, area=60.0, texels_per_m2=20.0), hm.CONCRETE)
        self.assertEqual(self.cls(img, base=hm.CONCRETE, area=900.0, texels_per_m2=120.0), hm.CONCRETE)

    def test_grey_grate_is_metal(self):
        rgb, cover = grate()
        self.assertEqual(self.cls(rgb, cover, base=hm.SIGN), hm.METAL)
        white = rgb.copy()
        white[:, ::6] = 245
        self.assertEqual(self.cls(white, cover, base=hm.SIGN), hm.SIGN)   # white paint: lettering, not a grate
        self.assertEqual(self.cls(rgb, np.ones(cover.shape, bool), base=hm.SIGN), hm.SIGN)  # not see-through

    def test_overhead_truss_is_metal(self):
        y, x = np.mgrid[0:32, 0:128]
        lum = np.full((32, 128), 20.0)
        lum[(np.abs((x % 32) - y) < 2) | (np.abs((x % 32) - (31 - y)) < 2)] = 120
        lum[:2], lum[-2:] = 120, 120
        lum += noise(6, lum.shape, 8)
        self.assertEqual(self.cls(grey(lum), base=hm.CONCRETE, wall=0.0, ceil=1.0), hm.METAL)
        self.assertEqual(self.cls(grey(lum), base=hm.CONCRETE, wall=1.0, ceil=0.0), hm.CONCRETE)

    def test_car_parts_and_painted_sky_keep_their_class(self):
        for keep in (hm.CAR, hm.SKY):
            self.assertEqual(self.cls(planks(), base=keep), keep)
            self.assertEqual(self.cls(facade(), base=keep, area=2000.0, texels_per_m2=8.0), keep)


class MaterialClass(unittest.TestCase):
    def test_refined_class_is_marked(self):
        m = hm.Material((1, 2), rgba(planks()), False, usage())
        self.assertEqual((m.cls, m.overridden), (hm.WOOD, True))

    def test_plain_class_is_not_marked(self):
        m = hm.Material((1, 2), rgba(np.full((32, 32, 3), 90.0)), False, usage(wall=0.0, floor=1.0))
        self.assertFalse(m.overridden)

    def test_a_given_class_wins_and_is_marked(self):
        m = hm.Material((12345, 678), rgba(planks()), False, usage(), fixed=hm.METAL)
        self.assertEqual((m.cls, m.overridden), (hm.METAL, True))
        same = hm.Material((1, 2), rgba(np.full((32, 32, 3), 90.0)), False, usage(wall=0.0, floor=1.0),
                           fixed=hm.ASPHALT)
        self.assertEqual((same.cls, same.overridden), (hm.ASPHALT, False))  # what classify() gives anyway


def invented_mlb(entries, texels=4096):
    """An invented .MLB: the table of 16-byte entries (type, record offset, max u, max v) at the start,
    then the records (frame count, flat colour, frame texel offsets), then the texels. entries: (type, max u,
    max v, frame texel offsets); type 128 is a flat colour without a record."""
    table = 16 * len(entries)
    records, head = b"", b""
    for mtype, mu, mv, frames in entries:
        if mtype == hm.MLB_FLAT:
            head += struct.pack("<4i", mtype, 0, mu, mv)
            continue
        head += struct.pack("<4i", mtype, table + len(records), mu, mv)
        records += struct.pack("<%di" % (2 + len(frames)), len(frames), 7, *frames)
    return head + records + bytes(texels)


class DesignClasses(unittest.TestCase):
    """The remaster's own classes, named by material index in the track's .MLB (all invented)."""

    def setUp(self):
        base = 16 * 6 + 4 * 30          # past the table and the records
        self.mlb = invented_mlb([(16, 31, 15, [base]),                  # 0: a 32 x 16 texture
                                 (hm.MLB_FLAT, 0, 0, []),                # 1: a flat colour, no texture
                                 (64, 15, 15, [base + 512]),             # 2: a see-through 16 x 16 texture
                                 (16, 31, 15, [base]),                   # 3: the texture of 0 again
                                 (16, 15, 15, [base + 768, base + 1024]),  # 4: two frames: the first names it
                                 (160, 7, 7, [base + 2048])])            # 5: a fake reflection
        self.base = base

    def test_indices_of_the_textured_materials(self):
        b = self.base
        self.assertEqual(hm.material_indices(self.mlb), {(b, 31 | 15 << 16): 0, (b + 512, 15 | 15 << 16): 2,
                                                         (b + 768, 15 | 15 << 16): 4, (b + 2048, 7 | 7 << 16): 5})

    def test_design_classes_by_index(self):
        saved = hm.DESIGN_CLASSES.get("TEST")
        hm.DESIGN_CLASSES["TEST"] = {hm.SIGN: [2], hm.WOOD: [0, 1]}
        try:
            b = self.base
            self.assertEqual(hm.design_classes("TEST", self.mlb), {(b + 512, 15 | 15 << 16): hm.SIGN,
                                                                   (b, 31 | 15 << 16): hm.WOOD})
            self.assertEqual(hm.design_classes("TEST", None), {})        # no .MLB: the rules decide
            self.assertEqual(hm.design_classes("OTHER TRACK", self.mlb), {})
        finally:
            if saved is None:
                del hm.DESIGN_CLASSES["TEST"]
            else:
                hm.DESIGN_CLASSES["TEST"] = saved

    def test_the_table_names_materials_by_index_only(self):
        for track, by_class in hm.DESIGN_CLASSES.items():
            for cls, indices in by_class.items():
                self.assertIn(cls, range(len(hm.CLASS_NAMES)))
                self.assertTrue(all(isinstance(n, int) and 0 <= n < 4096 for n in indices), track)
                self.assertEqual(len(indices), len(set(indices)), track)
            every = [n for ns in by_class.values() for n in ns]
            self.assertEqual(len(every), len(set(every)), track)   # one class per material


class GlassChoices(unittest.TestCase):
    """The glass pass's own choices, named by material index in the track's .MLB (all invented)."""

    def test_choices_by_index(self):
        base = 16 * 3 + 4 * 9
        mlb = invented_mlb([(16, 31, 15, [base]), (hm.MLB_FLAT, 0, 0, []), (16, 15, 15, [base + 512])])
        saved = glass_textures.GLASS_CHOICES.get("TEST")
        glass_textures.GLASS_CHOICES["TEST"] = {0: True, 1: False, 2: False}
        try:
            self.assertEqual(glass_textures.glass_choices("TEST", mlb), {(base, 31 | 15 << 16): True,
                                                                       (base + 512, 15 | 15 << 16): False})
            self.assertEqual(glass_textures.glass_choices("TEST", None), {})   # no .MLB: the test decides
            self.assertEqual(glass_textures.glass_choices("OTHER TRACK", mlb), {})
        finally:
            if saved is None:
                del glass_textures.GLASS_CHOICES["TEST"]
            else:
                glass_textures.GLASS_CHOICES["TEST"] = saved

    def test_the_choices_name_materials_by_index_only(self):
        for track, by_index in glass_textures.GLASS_CHOICES.items():
            self.assertTrue(all(isinstance(n, int) and 0 <= n < 4096 for n in by_index), track)
            self.assertTrue(all(isinstance(v, bool) for v in by_index.values()), track)
        self.assertFalse(hasattr(glass_textures, "OVERRIDES"))


class StreetLampClasses(unittest.TestCase):
    """material_classes measures the texel density from the faces' uv as the HD stage does, refines, and gives the
    materials of the design classes their class (named by index in the track's .MLB)."""

    def geo(self, metres, texels):
        # Two upright triangles making a square wall of `metres` per side, mapped once over the material.
        s = float(metres)
        P = [[(0, 0, 0), (s, 0, 0), (s, s, 0)], [(0, 0, 0), (s, s, 0), (0, s, 0)]]
        uv = np.array([[(0, 256), (256, 256), (256, 0)], [(0, 256), (256, 0), (0, 0)]], np.float64)
        w, h = texels
        size = (w - 1) | ((h - 1) << 16)
        geo = street_lamps.TrackGeo(P, [5, 5], [7, 7], [size, size], [255, 255])
        geo.uv = uv
        return geo

    def test_density_and_refine(self):
        tex = rgba(facade())

        def atlas(b, w, h):
            return tex

        big = street_lamps.material_classes(self.geo(50.0, (64, 64)), atlas)   # 2500 m2, 1.6 texels per m2
        self.assertTrue((big == hm.FACADE).all())
        small = street_lamps.material_classes(self.geo(5.0, (64, 64)), atlas)  # 25 m2: not a building
        self.assertFalse((small == hm.FACADE).any())

    def test_design_class_by_index(self):
        tex = rgba(facade())
        mlb = invented_mlb([(hm.MLB_FLAT, 0, 0, []), (16, 63, 63, [7])])   # material 1: the 64 x 64 texture at 7

        def atlas(b, w, h):
            return tex

        hm.DESIGN_CLASSES["TEST"] = {hm.METAL: [1]}
        try:
            cls = street_lamps.material_classes(self.geo(50.0, (64, 64)), atlas, "TEST", mlb=mlb)
            self.assertTrue((cls == hm.METAL).all())
            self.assertTrue((street_lamps.material_classes(self.geo(50.0, (64, 64)), atlas, "TEST") == hm.FACADE).all())
        finally:
            del hm.DESIGN_CLASSES["TEST"]


if __name__ == "__main__":
    unittest.main()
