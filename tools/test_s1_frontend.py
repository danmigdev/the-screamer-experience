"""Synthetic tests for the S1 front-end assets (tools/s1_frontend.py). Every fixture is invented here:
no original game data, palette, picture, glyph or model is used."""
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image
import s1_frontend as fe


# ---- Synthetic original-format writers --------------------------------------------------------

def pcx_bytes(idx, palette, rle=False):
    h, w = idx.shape
    header = bytearray(128)
    header[0], header[1], header[2], header[3] = 10, 5, 1, 8
    struct.pack_into('<4H', header, 4, 0, 0, w - 1, h - 1)
    header[65] = 1
    struct.pack_into('<H', header, 66, w)
    if rle:
        body = bytearray()
        for row in idx:
            x = 0
            while x < w:
                n = 1
                while x + n < w and row[x + n] == row[x] and n < 63:
                    n += 1
                if n > 1 or row[x] >= 0xC0:
                    body += bytes([0xC0 | n, int(row[x])])
                else:
                    body.append(int(row[x]))
                x += n
    else:
        assert idx.max() < 0xC0
        body = idx.astype(np.uint8).tobytes()
    return bytes(header) + bytes(body) + b'\x0c' + palette.astype(np.uint8).tobytes()


def col_bytes(seed):
    rng = np.random.default_rng(seed)
    return rng.integers(0, 64, (256, 3), dtype=np.uint8).tobytes()


def spr_bytes(sprites):
    """sprites: list of (dx, dy, indices HxW)."""
    pixels, table = b'', b''
    for dx, dy, idx in sprites:
        h, w = idx.shape
        table += struct.pack('<2i3I', dx, dy, w, h, len(pixels))
        pixels += idx.astype(np.uint8).tobytes()
    return struct.pack('<2I', len(sprites), len(pixels)) + table + pixels


def fnt_bytes(fonts):
    """fonts: list of (height, first, [shades HxW (0..15)])."""
    out = bytes([len(fonts) - 1])
    for h, first, chars in fonts:
        out += struct.pack('<3I', h, first, len(chars))
    pixels, tables = b'', b''
    for h, first, chars in fonts:
        for shades in chars:
            w = shades.shape[1]
            padded = np.zeros((h, (w + 1) // 2 * 2), np.uint8)
            padded[:, :w] = shades
            packed = (padded[:, 0::2] << 4) | padded[:, 1::2]
            tables += struct.pack('<2I', w, len(pixels))
            pixels += packed.astype(np.uint8).tobytes()
    return out + tables + struct.pack('<I', len(pixels)) + pixels


def object_3dx(blocks):
    """blocks: list of dict(name, position, vertices [(x, y, z)], uvs [(u, v)], faces [(material, colour,
    [vertex indices])], flags). One LOD table entry per block, the same in all three LODs."""
    head = 0x324
    body = b''
    offsets = []
    for b in blocks:
        start = head + len(body)
        nv, nf = len(b['vertices']), len(b['faces'])
        mesh_size = 0x78 + 36 * nf
        voff = start + mesh_size
        uvoff = voff + 6 * nv + 6
        posoff = uvoff + 6 * nv
        mesh = struct.pack('<10i', 100, 0, 0, posoff, nv, nf, b.get('flags', 0x200), voff, 0, uvoff)
        mesh += struct.pack('<16i', *([0] * 16)) + b['name'].encode()[:8].ljust(8, b'\0') + bytes(8)
        for material, colour, idx in b['faces']:
            nx, ny, nz = b.get('normal', (0, -16384, 0))
            mesh += struct.pack('<4H', 0, colour, material, len(idx)) + struct.pack('<5H', *([i * 6 for i in idx] + [0] * (5 - len(idx))))
            mesh += bytes(2) + struct.pack('<4i', nx, ny, nz, 0)
        assert len(mesh) == mesh_size
        verts = b''.join(struct.pack('<3h', *v) for v in b['vertices']) + struct.pack('<3h', 32767, 32767, 32767)
        uvs = b''.join(struct.pack('<3H', u, v, 0) for u, v in b['uvs'])
        pos = bytes(16) + struct.pack('<3i', *b['position'])
        offsets.append(start)
        body += mesh + verts + uvs + pos
    header = bytearray(head)
    struct.pack_into('<i', header, 0, 500)
    struct.pack_into('<2i', header, 0x10, -1, len(blocks))
    for table in (0x18, 0x11C, 0x220):
        struct.pack_into('<%di' % len(offsets), header, table, *offsets)
    return bytes(header) + body


QUAD = [(-256, 0, -256), (256, 0, -256), (256, 0, 256), (-256, 0, 256)]
QUAD_UV = [(0, 0), (255, 0), (255, 255), (0, 255)]
TRI = [(0, 0, 0), (512, 0, 0), (0, 512, 0)]


def mlb_bytes():
    """Material table: 0 opaque 8x8 (1 frame), 16 letter 6x10 (12 frames), 32 car 8x8 (8 frames: paint
    jobs at 0 and 4), 48 flat, 64 see-through 4x4, 80 end. Texels follow the records."""
    table = bytearray(96)
    texels = bytearray()
    records = bytearray()
    rec_base = 96

    def material(offset, mtype, w, h, frames):
        bases = []
        for k in range(frames):
            bases.append(len(texels))
            for v in range(h + 1):
                texels.extend(bytes(((k * 7 + v * 3 + u) % 250) + 1 for u in range(w + 1)))
                texels.extend(bytes(256 - (w + 1)))
        rec = rec_base + len(records)
        struct.pack_into('<4i', table, offset, mtype, rec, w, h)
        records.extend(struct.pack('<2i', frames, 5) + struct.pack('<%di' % frames, *bases))
        return bases

    plan = [(0, 16, 7, 7, 1), (16, 16, 5, 9, 12), (32, 64, 7, 7, 8), (64, 224, 3, 3, 1)]
    for offset, mtype, w, h, frames in plan:
        material(offset, mtype, w, h, frames)
    struct.pack_into('<4i', table, 48, 128, 0, 0, 0)
    struct.pack_into('<4i', table, 80, 0, 0, 0, 0)
    start = rec_base + len(records)
    out = bytes(table) + bytes(records)
    # Rebase the texel offsets onto the final file layout.
    out = bytearray(out)
    for offset, *_ in plan:
        rec = struct.unpack_from('<i', out, offset + 4)[0]
        n = struct.unpack_from('<i', out, rec)[0]
        for k in range(n):
            struct.pack_into('<i', out, rec + 8 + 4 * k, struct.unpack_from('<i', out, rec + 8 + 4 * k)[0] + start)
    return bytes(out) + bytes(texels) + bytes(256 * 4)


def make_extraction(root):
    """A complete synthetic extraction (every member s1_frontend needs, invented content)."""
    root = Path(root)
    for folder in ('GRAF', 'MENU', 'LOCAL', 'GEN', 'SOUND', 'MUSIC', 'MAP1H', 'GAME'):
        (root/folder).mkdir(parents=True)
    rng = np.random.default_rng(7)
    yy, xx = np.mgrid[0:400, 0:640]
    for k, name in enumerate(fe.PICTURES):
        idx = ((xx // 16 + yy // 16 + k) % 160 + 1).astype(np.uint8)
        pal = rng.integers(0, 256, (256, 3), dtype=np.uint8)
        (root/'GRAF'/(name + '.PCX')).write_bytes(pcx_bytes(idx, pal))
    (root/'MENU/MENU.COL').write_bytes(col_bytes(1))
    (root/'MAP1H/MAP1.COL').write_bytes(col_bytes(2))
    logos = [(0, 0, np.pad(np.full((12, 20), 40 + k, np.uint8), 2)) for k in range(3)]
    (root/'GRAF/LOGOH.SPR').write_bytes(spr_bytes(logos))
    menu = [(k % 3, 1, np.pad(np.full((6, 10 + k), 30 + k, np.uint8), 1)) for k in range(29)]
    menu[5] = (0, 0, np.zeros((0, 0), np.uint8))      # an empty sprite slot
    (root/'GRAF/MENUH.SPR').write_bytes(spr_bytes(menu))

    def glyphs(h, n):
        out = []
        for k in range(n):
            w = 3 + k % 5
            g = np.zeros((h, w), np.uint8)
            g[1:h - 1, 1:w - 1] = 15
            g[h - 1, 1:w] = 1
            out.append(g if k else np.zeros((h, 4), np.uint8))   # code 32: a blank space
        return out
    (root/'GRAF/ATTRH.FNT').write_bytes(fnt_bytes([(9, 32, glyphs(9, 20))]))
    (root/'GRAF/MENUH.FNT').write_bytes(fnt_bytes([(7, 32, glyphs(7, 12)), (11, 40, glyphs(11, 6))]))
    # The race screen's art (S1-072 increment 5a, --race-screen): an invented two-face font (face 0: codes 32..51) and an
    # invented sprite bank of five (the first four: the start lights).
    (root/'GAME/GAMEH.FNT').write_bytes(fnt_bytes([(13, 32, glyphs(13, 20)), (5, 48, glyphs(5, 10))]))
    lights = [(-2 + k, 3, np.pad(np.full((5, 14), 60 + k, np.uint8), 1)) for k in range(5)]
    (root/'GAME/GAMEH.SPR').write_bytes(spr_bytes(lights))
    (root/'MENU/MENU.MLB').write_bytes(mlb_bytes())
    letter = dict(name='cube', position=(0, 0, 0), vertices=QUAD, uvs=QUAD_UV,
                  faces=[(16, 0, [0, 1, 2, 3]), (0, 0, [3, 2, 1, 0])])
    (root/'MENU/ALETTER.3DX').write_bytes(object_3dx([letter]))
    for k in range(7):
        body = dict(name='shell', position=(0, 0, 0), vertices=QUAD, uvs=QUAD_UV, faces=[(32, 0, [0, 1, 2, 3])])
        wheel = dict(name='wheel', position=(300, 100, -400), vertices=TRI, uvs=QUAD_UV[:3], faces=[(48, 9, [0, 1, 2])],
                     flags=1)
        (root/'MENU'/('AAUTO%02d.3DX' % k)).write_bytes(object_3dx([body, wheel]))
    (root/'MENU/ASHADOW.3DX').write_bytes(object_3dx([dict(name='shade', position=(0, 0, 0), vertices=QUAD,
                                                           uvs=QUAD_UV, faces=[(64, 0, [0, 1, 2, 3])], flags=0x20)]))
    for k in range(1, 7):
        blocks = [dict(name='route%d' % k, position=(1000 * b, 0, -500 * b), vertices=QUAD, uvs=QUAD_UV,
                       faces=[(48, 50 + b, [0, 1, 2, 3]), (48, 60, [0, 1, 2])], flags=1) for b in range(2)]
        (root/'MENU'/('AMAP%d.3DX' % k)).write_bytes(object_3dx(blocks))
    for name in fe.TEXTS:
        (root/'LOCAL'/name).write_bytes(b'* synthetic\r\nLINE ONE\r\n#\r\nLINE TWO\r\n')
    # An invented SOUND_FX table in the files' format (nine rows: the menu sounds of the S1 pages, S1-072 increment 3b),
    # each row with its own volume, loop words, pitch and pan.
    rows = ((0x6800, 0, 0, 0, 0xf400, 0x0c00), (0x7fff, 1, 6, 0, 0x10c00, 0xf400), (0x5400, 0, 0, 2, 0x11800, 0x1800),
            (0x7a00, 0, 0, 0, 0xe800, 0xe800), (0x4c00, 2, 0, 0, 0x10400, 0x0400), (0x7000, 0, 5, 0, 0xfc00, 0xfc00),
            (0x3800, 0, 0, 7, 0x16000, 0x3000), (0x2400, 0, 0, 0, 0x13000, 0x0000), (0x7400, -1, 0, 0, 0x0d000, 0xd000))
    (root/'GEN/MENU.DTR').write_bytes(b'SOUND_FX\r\n*\tname\tvolume\tloop\tloop_start\tloop_leng\tpitch\tpan\r\n' + b''.join(
        b'\tsmenu%d\tx%08x\td%d\td%d\td%d\tx%08x\tx%08x\r\n' % (k, vol, loop, start, length, pitch, 0x01000000 | pan)
        for k, (vol, loop, start, length, pitch, pan) in enumerate(rows, 1)) + b'END_LIST\r\n')
    for k in range(1, 10):
        (root/'SOUND'/('MENU%d.RAW' % k)).write_bytes(bytes((128 + (i * k) % 50) for i in range(200)))
    (root/'SOUND/OTHER.RAW').write_bytes(bytes(range(100)))
    for name in ('MELODIC.BNK', 'DRUM.BNK', 'MUSIC1.HMP'):
        (root/'MUSIC'/name).write_bytes(('synthetic ' + name).encode() * 4)
    return root


def bicubic_runner(calls):
    """A stand-in for the guarded inference: bicubic x4 into the output directory, counting calls."""
    def run(root, model, source, destination):
        calls.append((root, model, sorted(os.listdir(source))))
        for name in os.listdir(source):
            with Image.open(os.path.join(source, name)) as im:
                im.resize((im.width * 4, im.height * 4), Image.BICUBIC).save(os.path.join(destination, name))
    return run


def write_minimal_pack(directory, network='cpu-bicubic-x4', upscaler=None, letter_marks='scale4x', race_screen='gameh'):
    """The smallest pack validate_pack accepts (for generation-receipt tests that do not run the stage); letter_marks,
    race_screen: the recipe's explicit methods recorded in the manifest (None: none, as the historical recipes)."""
    directory = Path(directory)
    directory.mkdir()
    Image.new('RGBA', (8, 8), (10, 20, 30, 255)).save(directory/'S1FE_atlas.png')
    (directory/'S1FE_menu.smnu').write_bytes(b'SMNU' + struct.pack('<7I', 1, 0, 0, 0, 0, 256, 1) + bytes(1024))
    methods = dict(sprites=network, pictures=network, menu_textures=network, fonts='scale4x-shades')
    if letter_marks:
        methods['menu_letter_marks'] = letter_marks
    if race_screen:
        methods['race_screen'] = race_screen
    manifest = dict(format=fe.FORMAT, version=fe.VERSION, upscaler=upscaler, methods=methods,
                    palettes=[], atlas=dict(file='S1FE_atlas.png', width=8, height=8), sprites=[], fonts=[], pictures=[],
                    menu_objects=dict(file='S1FE_menu.smnu', hd_materials=0,
                                      objects=[dict(name=n) for n in fe.MENU_OBJECTS]),
                    texts=[], tables=[], sounds=[], music=[])
    manifest['files'] = [dict(path=p.name, size=p.stat().st_size, sha256=fe.digest(p)) for p in sorted(directory.iterdir())]
    (directory/fe.MANIFEST).write_text(json.dumps(manifest) + '\n')
    return manifest


def read_smnu(path):
    data = Path(path).read_bytes()
    assert data[:4] == b'SMNU'
    version, objects, parts, vertices, indices, aw, ah = struct.unpack_from('<7I', data, 4)
    o = 32
    objs = []
    for _ in range(objects):
        name = data[o:o + 32].split(b'\0')[0].decode()
        first, count, variants, sv, sf, tris = struct.unpack_from('<6I', data, o + 32)
        objs.append(dict(name=name, first=first, count=count, variants=variants, triangles=tris))
        o += 64
    prts = []
    for _ in range(parts):
        obj, variant, start, count = struct.unpack_from('<4I', data, o + 32)
        offset = struct.unpack_from('<3f', data, o + 48)
        prts.append(dict(object=obj, variant=variant, start=start, count=count, offset=offset))
        o += 64
    verts = np.frombuffer(data, np.dtype([('pos', '<f4', 3), ('normal', '<f4', 3), ('uv', '<f4', 2), ('color', '<u4'),
                                          ('pattern', '<u4'), ('base', '<u4'), ('size', '<u4')]), vertices, o)
    o += 48 * vertices
    idx = np.frombuffer(data, '<u4', indices, o)
    o += 4 * indices
    assert len(data) == o + aw * ah * 4, 'trailing or missing atlas bytes'
    return dict(version=version, objects=objs, parts=prts, vertices=verts, indices=idx, atlas=(aw, ah))


# ---- Tests ------------------------------------------------------------------------------------

class FormatTests(unittest.TestCase):
    def test_pcx_literal_and_run_length_decoding(self):
        idx = np.array([[1, 1, 1, 200, 200, 3], [7, 7, 7, 7, 7, 7]], np.uint8)
        pal = np.arange(768, dtype=np.uint32).reshape(256, 3).astype(np.uint8)
        out, palette = fe.read_pcx(pcx_bytes(idx, pal, rle=True))
        np.testing.assert_array_equal(out, idx)
        np.testing.assert_array_equal(palette, pal)
        out, _ = fe.read_pcx(pcx_bytes(idx % 0xC0, pal))
        np.testing.assert_array_equal(out, idx % 0xC0)

    def test_malformed_pcx_and_palettes_are_rejected(self):
        idx = np.ones((4, 4), np.uint8)
        good = pcx_bytes(idx, np.zeros((256, 3), np.uint8))
        for bad in (good[:100], good[:-769] + b'\x0b' + good[-768:], b'\x0b' + good[1:], good[:130] + bytes(769)):
            with self.subTest(size=len(bad)), self.assertRaises(fe.FormatError):
                fe.read_pcx(bad)
        with self.assertRaises(fe.FormatError):
            fe.vga_palette(bytes([64]) * 768)
        with self.assertRaises(fe.FormatError):
            fe.vga_palette(bytes(700))
        np.testing.assert_array_equal(fe.vga_palette(bytes([63, 0, 32]) * 256)[0], [255, 0, 130])

    def test_scale2x_keeps_values_and_sharp_diagonals(self):
        img = np.array([[0, 0, 0], [0, 5, 0], [0, 0, 9]], np.uint8)
        up = fe.scale4x(img)
        self.assertEqual(up.shape, (12, 12))
        self.assertTrue(set(np.unique(up)) <= {0, 5, 9})
        flat = np.full((2, 3), 4, np.uint8)
        np.testing.assert_array_equal(fe.scale2x(flat), np.full((4, 6), 4, np.uint8))
        # EPX rounds an inner corner: the empty texel of an L takes the L's value in that one corner.
        corner = fe.scale2x(np.array([[1, 1], [1, 0]], np.uint8))
        np.testing.assert_array_equal(corner[2:, 2:], [[1, 0], [0, 0]])
        np.testing.assert_array_equal(corner[:2, :2], [[1, 1], [1, 1]])

    def test_side_extension_is_deterministic_continuous_and_darkened(self):
        rng = np.random.default_rng(3)
        yy, xx = np.mgrid[0:40, 0:64]
        base = 80 + yy * 2 + xx
        rgb = np.clip(base[..., None] + rng.integers(-5, 6, (40, 64, 3)), 0, 255).astype(np.uint8)
        one, two = fe.side_extension(rgb, 32), fe.side_extension(rgb, 32)
        np.testing.assert_array_equal(one, two)
        self.assertEqual(one.shape, (40, 64, 3))
        left, right = one[:, :32].astype(float), one[:, 32:].astype(float)
        self.assertLess(np.abs(left[:, -1] - rgb[:, 0]).mean(), 30)      # seam continues the picture
        self.assertLess(np.abs(right[:, 0] - rgb[:, -1]).mean(), 30)
        self.assertLess(left[:, 0].mean(), left[:, -1].mean())           # darker away from the picture
        self.assertLess(right[:, -1].mean(), right[:, 0].mean())
        self.assertLess(left[:, 0].std(), rgb[:, 0].astype(float).std())  # and blurred

    def test_letter_marks_are_the_small_isolated_parts_of_a_glyph(self):
        # Invented cube frames 12 x 20 (two faces of 10 rows): a blank cube with a slight gradient, a "full stop" (a 3 x 2
        # dot on each face), a "colon" (two dots), a big glyph (a bar of 6 x 6), a dot touching the rim, and a frame
        # whose cube differs from the blank by one level only.
        h, w = 20, 12
        blank = np.zeros((h, w, 4), np.uint8)
        blank[..., 0] = np.arange(w)[None, :] * 3 + 20
        blank[..., 1] = 40
        blank[..., 2] = np.arange(h)[:, None] * 2 + 60
        blank[..., 3] = 255
        frames = {0: blank.copy()}
        def with_parts(*boxes):
            f = blank.copy()
            for x0, y0, x1, y1 in boxes:
                f[y0:y1, x0:x1, :3] = 230
            return f
        frames[14] = with_parts((4, 5, 7, 7), (4, 15, 7, 17))                 # '.'
        frames[26] = with_parts((4, 3, 7, 5), (4, 6, 7, 8))                   # ':' (two dots, one face)
        frames[33] = with_parts((3, 2, 9, 8))                                 # a big glyph: no mark
        frames[40] = with_parts((0, 4, 3, 6))                                 # on the cube's rim: no mark
        frames[41] = blank.copy()
        frames[41][..., 0] += 1                                               # the cube a level off: no glyph
        background, marks = fe.letter_marks(frames)
        np.testing.assert_array_equal(background, blank)
        self.assertEqual(sorted(marks), [14, 26])
        self.assertEqual(sorted(box for _, box in marks[14]), [(4, 5, 7, 7), (4, 15, 7, 17)])
        self.assertEqual(len(marks[26]), 2)
        for mask, (x0, y0, x1, y1) in marks[14]:
            self.assertEqual(int(mask.sum()), (x1 - x0) * (y1 - y0))

    def test_letter_marks_are_drawn_square_over_the_blank_cube(self):
        h, w, s = 20, 12, fe.SCALE
        blank = np.zeros((h, w, 4), np.uint8)
        blank[..., :3] = 40
        blank[..., 3] = 255
        dot = blank.copy()
        dot[5:7, 4:7, :3] = 230
        frames = {0: blank, 14: dot}
        g = 8
        def tile(img, ring):
            t = np.repeat(np.repeat(img, s, 0), s, 1)
            t = np.pad(t, ((g, g), (g, g), (0, 0)), mode='edge').copy()
            if ring:  # a "network" that draws the dot as a ring with a dark centre
                t[g + 5 * s + 2:g + 7 * s - 2, g + 4 * s + 2:g + 7 * s - 2, :3] = 10
            return t
        tiles = {0: tile(blank, False), 14: tile(dot, True)}
        untouched = tiles[0].copy()
        background, marks = fe.letter_marks(frames)
        fe.compose_letter_marks(frames, tiles, g, background, marks)
        out = tiles[14]
        core = out[g + 5 * s:g + 7 * s, g + 4 * s:g + 7 * s, :3]
        self.assertFalse(np.any(core == 10), "no ring: the network's dark centre is gone")
        self.assertGreater(float(np.mean(np.all(core == 230, axis=2))), 0.75, 'the dot is filled at its texels (scale4x rounds its corners)')
        self.assertTrue(np.all(core[s - 2:s + 2, s:2 * s] == 230), 'its centre')
        self.assertTrue(set(np.unique(core)) <= {40, 230}, "pixel art: only the dot's and the cube's values")
        self.assertTrue(np.all(out[g + 3 * s:g + 5 * s, g + 2 * s:g + 9 * s, :3] == 40), 'the blank cube around it')
        np.testing.assert_array_equal(tiles[0], untouched)
        np.testing.assert_array_equal(out[:g + 2 * s], tile(dot, True)[:g + 2 * s])  # beyond the margin: unchanged

    def test_pack_rejects_oversized_elements(self):
        with self.assertRaises(fe.FormatError):
            fe.pack([(2000, 10)], 1024)
        pos, height = fe.pack([(10, 5), (1020, 3), (4, 9)], 1024)
        self.assertEqual(len(set(pos)), 3)
        self.assertGreaterEqual(height, 9)


class PackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='tse-s1fe-test-')
        cls.root = Path(cls.temp.name)
        cls.extract = make_extraction(cls.root/'extract')
        cls.manifest = fe.generate(cls.extract, cls.root/'cpu', cpu=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_letter_mark_method_is_explicit_and_recorded(self):
        m = fe.generate(self.extract, self.root/'marks', cpu=True, letter_marks_method='scale4x')
        self.assertEqual(m['methods']['menu_letter_marks'], 'scale4x')
        self.assertEqual(m['methods']['menu_textures'], 'cpu-bicubic-x4')
        self.assertNotIn('menu_letter_marks', self.manifest['methods'])   # without the option: as before
        with self.assertRaises(ValueError):
            fe.generate(self.extract, self.root/'marks-bad', cpu=True, letter_marks_method='nearest')
        self.assertFalse((self.root/'marks-bad').exists())

    def test_race_screen_art_is_explicit_and_recorded(self):
        # S1-072 increment 5a: the race screen's big font (face 0 only) and its four start lights (in the race palette)
        # join the pack only with the recipe's explicit method; the other elements stay as they were.
        m = fe.generate(self.extract, self.root/'race', cpu=True, race_screen_method='gameh')
        self.assertEqual(m['methods']['race_screen'], 'gameh')
        self.assertNotIn('race_screen', self.manifest['methods'])   # without the option: as before
        fonts = {f['name']: f for f in m['fonts']}
        self.assertEqual(sorted(fonts), ['ATTRH.FNT/0', 'GAMEH.FNT/0', 'MENUH.FNT/0', 'MENUH.FNT/1'])
        f = fonts['GAMEH.FNT/0']
        self.assertEqual((f['file'], f['index'], f['height'], f['first'], f['count'], f['spacing']), ('GAMEH.FNT', 0, 13, 32, 20, 2))
        lights = [s for s in m['sprites'] if s['bank'] == 'GAMEH.SPR']
        self.assertEqual([s['name'] for s in lights], ['GAMEH.SPR/%d' % k for k in range(4)])   # the fifth is not taken
        atlas = np.asarray(Image.open(self.root/'race'/m['atlas']['file']))
        pals = {p['name']: np.frombuffer(bytes.fromhex(p['rgb']), np.uint8).reshape(256, 3) for p in m['palettes']}
        for k, s in enumerate(lights):
            self.assertEqual((s['palette'], s['role'], s['dx'], s['dy'], s['w'], s['h']), ('MAP1.COL', 'start_light', -2 + k, 3, 16, 7))
            x, y, w, h = s['rect']
            np.testing.assert_allclose(atlas[y + h // 2, x + w // 2, :3], pals['MAP1.COL'][60 + k], atol=3)
        # the menu's own elements: the same sprites and fonts as without the option
        self.assertEqual([s['name'] for s in m['sprites'] if s['bank'] != 'GAMEH.SPR'], [s['name'] for s in self.manifest['sprites']])
        for name in ('ATTRH.FNT/0', 'MENUH.FNT/0', 'MENUH.FNT/1'):
            self.assertEqual([g[:2] for g in fonts[name]['glyphs']],
                             [g[:2] for g in next(x for x in self.manifest['fonts'] if x['name'] == name)['glyphs']])
        with self.assertRaises(ValueError):
            fe.generate(self.extract, self.root/'race-bad', cpu=True, race_screen_method='gamel')
        self.assertFalse((self.root/'race-bad').exists())

    def test_race_screen_needs_its_members(self):
        extract = make_extraction(self.root/'extract-no-game')
        (extract/'GAME/GAMEH.SPR').unlink()
        fe.generate(extract, self.root/'no-game-plain', cpu=True)   # without the option the bank is not needed
        with self.assertRaises(fe.FormatError):
            fe.generate(extract, self.root/'no-game-race', cpu=True, race_screen_method='gameh')
        self.assertFalse((self.root/'no-game-race').exists())

    def test_cpu_pack_is_complete_and_valid(self):
        m = fe.validate_pack(self.root/'cpu')
        self.assertEqual((m['format'], m['version'], m['scale']), (fe.FORMAT, fe.VERSION, 4))
        self.assertEqual(m['methods']['sprites'], 'cpu-bicubic-x4')
        self.assertEqual(m['methods']['fonts'], 'scale4x-shades')
        self.assertIsNone(m['upscaler'])
        self.assertEqual(m['layout'], dict(width=640, height=400, display_aspect=[4, 3], low_set=[320, 200]))
        self.assertEqual(len(m['sprites']), 3 + 28)   # the empty MENUH slot is left out
        self.assertEqual([p['name'] for p in m['pictures']], [n + '.PCX' for n in fe.PICTURES])
        self.assertEqual({p['name'] for p in m['palettes']}, {'MENU.COL', 'MAP1.COL'} | {n + '.PCX' for n in fe.PICTURES})
        self.assertEqual([t['name'] for t in m['texts']], fe.TEXTS)
        self.assertEqual([s['name'] for s in m['sounds']], ['MENU%d.RAW' % k for k in range(1, 10)] + ['OTHER.RAW'])
        self.assertEqual(sorted(x['name'] for x in m['music']), ['DRUM.BNK', 'MELODIC.BNK', 'MUSIC1.HMP'])
        for row in m['texts'] + m['tables'] + m['sounds'] + m['music']:
            self.assertEqual((self.root/'cpu'/row['file']).read_bytes(), (self.extract/row['source']).read_bytes())

    def test_race_sound_tables_follow_the_extraction(self):
        source = make_extraction(self.root/'extract-race-sounds')
        for name in fe.RACE_SOUND_TABLES:
            path = source/name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b'SOUND_FX\r\nsbell d1 d0 d0 d0 d0 d0\r\nEND_LIST\r\n')
        directory = self.root/'sound-pack'
        fe.generate(source, directory, cpu=True)
        rows = fe.validate_pack(directory)['tables']
        self.assertEqual([r['source'] for r in rows], ['GEN/MENU.DTR', *fe.RACE_SOUND_TABLES])
        for row in rows:
            self.assertEqual((source/row['source']).read_bytes(), (directory/row['file']).read_bytes())

    def test_sprites_use_their_screen_palettes_and_placement(self):
        m = self.manifest
        atlas = np.asarray(Image.open(self.root/'cpu'/m['atlas']['file']))
        pals = {p['name']: np.frombuffer(bytes.fromhex(p['rgb']), np.uint8).reshape(256, 3) for p in m['palettes']}
        by = {s['name']: s for s in m['sprites']}
        cases = (('LOGOH.SPR/1', 'MAP1.COL', 41, 'logo_graffiti'), ('MENUH.SPR/15', 'MENU1H.PCX', 45, 'logo_screamer'),
                 ('MENUH.SPR/20', 'MENU.COL', 50, 'car_side_view'), ('MENUH.SPR/2', 'MENU1H.PCX', 32, 'arrow'))
        for name, palette, index, role in cases:
            s = by[name]
            self.assertEqual((s['palette'], s['role']), (palette, role))
            x, y, w, h = s['rect']
            self.assertEqual((w, h), (s['w'] * 4, s['h'] * 4))
            centre = atlas[y + h // 2, x + w // 2]
            np.testing.assert_allclose(centre[:3], pals[palette][index], atol=3)
            self.assertEqual(centre[3], 255)
            self.assertEqual(atlas[y + 1, x + 1, 3], 0)   # the transparent border texel
        self.assertEqual((by['MENUH.SPR/2']['dx'], by['MENUH.SPR/2']['dy']), (2, 1))

    def test_fonts_are_shade_glyphs_with_original_metrics(self):
        m = self.manifest
        atlas = np.asarray(Image.open(self.root/'cpu'/m['atlas']['file']))
        fonts = {f['name']: f for f in m['fonts']}
        self.assertEqual(sorted(fonts), ['ATTRH.FNT/0', 'MENUH.FNT/0', 'MENUH.FNT/1'])
        f = fonts['MENUH.FNT/1']
        self.assertEqual((f['height'], f['first'], f['count'], f['spacing']), (11, 40, 6, 2))
        space = fonts['ATTRH.FNT/0']['glyphs'][0]
        self.assertEqual(space[:2], [32, 4])
        self.assertEqual(space[2:], [0, 0, 0, 0])    # blank: an advance, no atlas cell
        code, width, x, y, w, h = f['glyphs'][2]
        self.assertEqual((code, width, w, h), (42, 5, 20, 44))
        cell = atlas[y:y + h, x:x + w]
        self.assertTrue(set(np.unique(cell[..., 3])) <= {0, 255})   # crisp coverage
        self.assertEqual(int(cell[h // 2, w // 2, 0]), 255)        # shade 15 -> grey 255
        self.assertEqual(int(cell[-2, w // 2, 0]), 17)             # shade 1 (the outline) -> 17
        self.assertTrue((cell[..., 0] == cell[..., 1]).all())

    def test_pictures_and_extensions(self):
        for pic in self.manifest['pictures']:
            with Image.open(self.root/'cpu'/pic['file']) as im:
                self.assertEqual((im.size, im.mode), ((2560, 1600), 'RGB'))
            with Image.open(self.root/'cpu'/pic['extension']['file']) as im:
                self.assertEqual(im.size, (2 * fe.EXTENSION, 400))
            self.assertEqual(pic['extension']['max_aspect'], fe.EXTENSION_ASPECT)

    def test_menu_objects_keep_every_face_and_variant(self):
        m = self.manifest['menu_objects']
        smnu = read_smnu(self.root/'cpu'/m['file'])
        self.assertEqual([o['name'] for o in smnu['objects']], fe.MENU_OBJECTS)
        objs = {o['name']: o for o in m['objects']}
        self.assertEqual(objs['ALETTER']['variants'], 12)            # one per character frame
        self.assertEqual(objs['AAUTO03']['variants'], 2)             # two paint jobs
        self.assertEqual(objs['AMAP2']['variants'], 1)
        self.assertEqual(objs['ALETTER']['triangles'], 4)
        self.assertEqual(objs['AMAP4']['triangles'], 6)
        for o in smnu['objects']:
            parts = smnu['parts'][o['first']:o['first'] + o['count']]
            self.assertEqual(sorted({p['variant'] for p in parts}), list(range(o['variants'])))
            tris = sum(p['count'] for p in parts if p['variant'] == 0) // 3
            self.assertEqual(tris, o['triangles'])
        self.assertEqual(int(smnu['indices'].max()), len(smnu['vertices']) - 1)
        # Letter frames: the variants address different texels of the same material.
        letter = smnu['objects'][0]
        bases = {}
        for p in smnu['parts'][letter['first']:letter['first'] + letter['count']]:
            v = smnu['vertices'][smnu['indices'][p['start']]]
            bases[p['variant']] = int(v['base'])
        self.assertEqual(len(set(bases.values())), 12)
        # Block positions are added to the vertices (metres) and recorded on the part.
        car = next(o for o in smnu['objects'] if o['name'] == 'AAUTO00')
        wheel = next(p for p in smnu['parts'][car['first']:car['first'] + car['count']] if p['offset'][0] != 0)
        np.testing.assert_allclose(wheel['offset'], (300 / 256, 100 / 256, -400 / 256), rtol=1e-6)
        first = smnu['vertices'][smnu['indices'][wheel['start']]]
        np.testing.assert_allclose(first['pos'], (300 / 256, 100 / 256, -400 / 256), rtol=1e-6)
        self.assertEqual(int(first['pattern']), fe.PATTERN_FLAT)
        # Visible-side normals: the stored face normal reversed.
        np.testing.assert_allclose(first['normal'], (0, 1, 0), atol=1e-6)
        # Paint jobs: frames 0 and 4 of the 8-frame car material.
        body = [p for p in smnu['parts'][car['first']:car['first'] + car['count']] if p['offset'][0] == 0]
        texels = {p['variant']: int(smnu['vertices'][smnu['indices'][p['start']]]['base']) for p in body}
        self.assertNotEqual(texels[0], texels[1])
        shadow = next(o for o in smnu['objects'] if o['name'] == 'ASHADOW')
        v = smnu['vertices'][smnu['indices'][smnu['parts'][shadow['first']]['start']]]
        self.assertEqual(int(v['pattern']), fe.PATTERN_ATLAS_ALPHA)

    def test_menu_hd_pack_covers_every_textured_material(self):
        m = self.manifest['menu_objects']
        smnu = read_smnu(self.root/'cpu'/m['file'])
        data = (self.root/'cpu'/m['hd']).read_bytes()
        self.assertEqual(data[:4], b'SCHD')
        version, scale, w, h, count = struct.unpack_from('<5I', data, 4)
        self.assertEqual((version, scale, count), (2, 4, m['hd_materials']))
        records = {}
        for i in range(count):
            base, size, x, y, rw, rh, info = struct.unpack_from('<7I', data, 24 + 28 * i)
            records[(base, size)] = (x, y, rw, rh, info)
            self.assertEqual((rw, rh), (((size & 0xFFFF) + 1) * 4, ((size >> 16) + 1) * 4))
            self.assertLessEqual(x + rw, w)
            self.assertLessEqual(y + rh, h)
        textured = {(int(v['base']), int(v['size'])) for v in smnu['vertices'] if (v['pattern'] & 0xFF) in (5, 6)}
        self.assertEqual(set(records), textured)
        with Image.open(self.root/'cpu'/m['hd_image']) as im:
            self.assertEqual(im.size, (w, h))

    def test_generation_is_deterministic(self):
        again = fe.generate(self.extract, self.root/'cpu-again', cpu=True)
        self.assertEqual(again['files'], self.manifest['files'])
        self.assertEqual((self.root/'cpu'/fe.MANIFEST).read_bytes(), (self.root/'cpu-again'/fe.MANIFEST).read_bytes())

    def test_default_method_runs_one_guarded_inference_and_records_provenance(self):
        calls = []
        identity = {'backend': 'synthetic', 'model': 'synthetic-x4'}
        m = fe.generate(self.extract, self.root/'network', runner=bicubic_runner(calls), root='RESOURCES',
                        model='MODEL', identity=identity)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ('RESOURCES', 'MODEL'))
        self.assertIn('atlas_rgb.png', calls[0][2])
        self.assertIn('pic_MENU1H.png', calls[0][2])
        self.assertEqual(m['methods']['pictures'], 'realesrgan-x4')
        self.assertEqual(m['methods']['fonts'], 'scale4x-shades')
        self.assertEqual(m['upscaler'], identity)
        fe.validate_pack(self.root/'network')

    def test_no_silent_cpu_fallback(self):
        with self.assertRaises(ValueError):
            fe.generate(self.extract, self.root/'no-runner')
        self.assertFalse((self.root/'no-runner').exists())

        def broken(root, model, source, destination):
            raise RuntimeError('inference failed')
        with self.assertRaises(RuntimeError):
            fe.generate(self.extract, self.root/'broken', runner=broken)
        with mock.patch.object(sys, 'argv', ['s1_frontend.py', '--extract', str(self.extract), '--out', str(self.root/'cli')]), \
             self.assertRaises(SystemExit):
            fe.main()
        with mock.patch.object(sys, 'argv', ['s1_frontend.py', '--extract', str(self.extract), '--out', str(self.root/'cli'),
                                             '--cpu-upscale', '--model', 'x']), self.assertRaises(SystemExit):
            fe.main()
        self.assertFalse((self.root/'cli').exists())

    def test_existing_output_is_not_adopted(self):
        (self.root/'exists').mkdir()
        with self.assertRaises(FileExistsError):
            fe.generate(self.extract, self.root/'exists', cpu=True)

    def test_validate_pack_detects_changed_missing_and_unlisted_files(self):
        for case in ('changed', 'missing', 'unlisted', 'format'):
            copy = self.root/('copy-' + case)
            shutil.copytree(self.root/'cpu', copy)
            if case == 'changed':
                with open(copy/'text/MENU.TXT', 'ab') as f:
                    f.write(b'x')
            elif case == 'missing':
                (copy/'sound/MENU3.RAW').unlink()
            elif case == 'unlisted':
                (copy/'extra.bin').write_bytes(b'unlisted')
            else:
                m = json.loads((copy/fe.MANIFEST).read_text())
                m['version'] = 2
                (copy/fe.MANIFEST).write_text(json.dumps(m))
            with self.subTest(case=case), self.assertRaises(fe.FormatError):
                fe.validate_pack(copy)

    def test_previews(self):
        out = self.root/'preview'
        fe.preview(self.root/'cpu', out)
        names = {p.name for p in out.iterdir()}
        self.assertIn('atlas_on_checker.png', names)
        self.assertIn('picture_MENU1H_21x9.png', names)
        with Image.open(out/'picture_LOAD3H_16x9.png') as im:
            self.assertEqual(im.size, (1280, 720))


class MalformedInputTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tse-s1fe-bad-')
        self.root = Path(self.temp.name)
        self.extract = make_extraction(self.root/'extract')

    def tearDown(self):
        self.temp.cleanup()

    def expect_failure(self, error=fe.FormatError):
        with self.assertRaises(error):
            fe.generate(self.extract, self.root/'out', cpu=True)

    def test_missing_member(self):
        (self.extract/'GRAF/NETH.PCX').unlink()
        self.expect_failure()
        self.assertFalse((self.root/'out').exists())

    def test_wrong_picture_size(self):
        (self.extract/'GRAF/MENU2H.PCX').write_bytes(pcx_bytes(np.ones((200, 320), np.uint8), np.zeros((256, 3), np.uint8)))
        self.expect_failure()

    def test_material_outside_the_library(self):
        letter = dict(name='cube', position=(0, 0, 0), vertices=QUAD, uvs=QUAD_UV, faces=[(65520, 0, [0, 1, 2, 3])])
        (self.extract/'MENU/ALETTER.3DX').write_bytes(object_3dx([letter]))
        self.expect_failure()

    def test_invalid_face_vertex(self):
        data = bytearray(object_3dx([dict(name='broken', position=(0, 0, 0), vertices=QUAD, uvs=QUAD_UV,
                                          faces=[(48, 1, [0, 1, 2, 3])])]))
        struct.pack_into('<H', data, 0x324 + 0x78 + 8, 6 * 40)   # vertex offset past the list
        (self.extract/'MENU/AMAP3.3DX').write_bytes(bytes(data))
        self.expect_failure()

    def test_truncated_font(self):
        (self.extract/'GRAF/MENUH.FNT').write_bytes((self.extract/'GRAF/MENUH.FNT').read_bytes()[:40])
        self.expect_failure()


if __name__ == '__main__':
    unittest.main()
