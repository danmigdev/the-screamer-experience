"""Synthetic tests of the race screen's HUD art stage (tools/hud_assets.py, S1-072 increment 5b): invented GAME files
(labels picture, rev counter picture, a font of seven faces, a sprite bank, a palette, a wall map), never the user's."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hud_assets  # noqa: E402
import scrspr  # noqa: E402


def pkc(mask, value):
    """A run-length picture (scrspr.read_pkc's layout) of a 640-wide boolean mask in one invented colour index."""
    flat = mask.reshape(-1)
    out, pos, n = bytearray(), 0, len(flat)
    while pos < n:
        start = pos
        while pos < n and not flat[pos]:
            pos += 1
        if pos > start:
            out += struct.pack('<i', -(pos - start))
        start = pos
        while pos < n and flat[pos]:
            pos += 1
        if pos > start:
            out += struct.pack('<i', pos - start) + bytes([value]) * (pos - start)
    return bytes(out)


def fnt(faces):
    """A font file (scrspr.read_fnt's layout): faces = [(height, first, [shade arrays])]."""
    heads, tables, pix = b'', b'', bytearray()
    for height, first, chars in faces:
        heads += struct.pack('<3I', height, first, len(chars))
        for sh in chars:
            w = sh.shape[1]
            stride = (w + 1) // 2
            tables += struct.pack('<2I', w, len(pix))
            padded = np.zeros((height, stride * 2), np.uint8)
            padded[:, :w] = sh
            pix += bytes((padded[:, 0::2] << 4 | padded[:, 1::2]).astype(np.uint8).reshape(-1))
    return bytes([len(faces) - 1]) + heads + tables + struct.pack('<I', len(pix)) + bytes(pix)


def spr(sprites):
    """A sprite bank (scrspr.read_spr's layout): sprites = [(dx, dy, index array)]."""
    head, pix = b'', bytearray()
    for dx, dy, idx in sprites:
        h, w = idx.shape
        head += struct.pack('<2i3I', dx, dy, w, h, len(pix))
        pix += idx.astype(np.uint8).tobytes()
    return struct.pack('<2I', len(sprites), len(pix)) + head + bytes(pix)


def mmp(walls):
    """A wall map (scrspr.read_mmp_walls's list 3): one cell holding the invented walls (x0, z0, x1, z1 in units)."""
    rows = [-1] * 256
    rows[0] = 1024
    cells = [-1] * 256
    cells[0] = 2048
    cell = bytearray(64)
    struct.pack_into('<i', cell, 12, 2112)
    struct.pack_into('<i', cell, 0x14 + 12, len(walls))
    recs = b''.join(bytes(12) + struct.pack('<4i', *w) + bytes(0x1C - 28) for w in walls)
    return struct.pack('<256i', *rows) + struct.pack('<256i', *cells) + bytes(cell) + recs


def write_track(root, track, walls, palette_factor):
    folder = Path(root)/(track + 'H')
    folder.mkdir(parents=True)
    (folder/(track + '.COL')).write_bytes(bytes((i * palette_factor) % 64 for i in range(768)))
    (folder/(track + '.MMP')).write_bytes(mmp(walls))


def write_extraction(root, track='MAP1'):
    """Invented shared GAME members and one track's palette and radar walls."""
    game = Path(root)/'GAME'
    game.mkdir(parents=True)
    labels = np.zeros((200, 640), bool)
    labels[4:12, 10:40] = labels[4:12, 560:620] = True                       # two words on the top band
    for y in (100, 132, 164):
        labels[y:y + 8, 10:70] = True                                         # one word on each lower band
    (game/'IMPLET_H.PKC').write_bytes(pkc(labels, 17))
    dial = np.zeros((400, 640), bool)
    dial[300:390, 470:630] = True
    (game/'IMPRES_H.PKC').write_bytes(pkc(dial, 33))
    glyph = np.array([[0, 5, 15, 5], [5, 15, 0, 15], [15, 0, 0, 15], [5, 15, 15, 5]], np.uint8)
    face = (4, ord('0'), [glyph, np.roll(glyph, 1, axis=1), np.zeros((4, 0), np.uint8)])
    (game/'GAMEH.FNT').write_bytes(fnt([face] * 7))
    sprites = [(0, 0, np.full((3, 3), 40 + k, np.uint8)) for k in range(4)]
    sprites += [(-2, -3, np.array([[0, 9], [9, 9]], np.uint8)), (-1, -1, np.array([[12]], np.uint8))]
    (game/'GAMEH.SPR').write_bytes(spr(sprites))
    write_track(root, track, [(0, 0, 2560, 0), (2560, 0, 2560, 5120)], 7)


def write_minimal_hud(content, track='MAP1', *, per_track=False, **unused):
    """A complete HUD set (CPU method) from invented members, written into an existing content directory."""
    with tempfile.TemporaryDirectory(prefix='tse-hud-fixture-') as temp:
        write_extraction(temp, track)
        return hud_assets.generate(temp, content, track=track, per_track=per_track, cpu=True)


class HudAssetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tse-hud-test-')
        self.root = Path(self.temp.name)
        self.extract = self.root/'extract'
        write_extraction(self.extract)
        self.out = self.root/'content'
        self.out.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_generates_and_validates_the_cpu_set(self):
        manifest = hud_assets.generate(self.extract, self.out, cpu=True)
        self.assertEqual((manifest['format'], manifest['version'], manifest['track']), ('tse-s1-hud', 1, 'MAP1'))
        self.assertEqual(manifest['methods'], {'pictures': 'cpu-bicubic-x4', 'sprites': 'cpu-bicubic-x4', 'fonts': 'scale4x',
                                               'radar_walls': 'mmp-wall-list'})
        self.assertIsNone(manifest['upscaler'])
        self.assertEqual(hud_assets.validate(self.out), manifest)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ['GAME_hud.bin', 'GAME_hud.json', 'GAME_hud.png'])
        data = (self.out/'GAME_hud.bin').read_bytes()
        self.assertEqual(data[:4], b'SHUD')
        version, scale, w, h, count = struct.unpack_from('<5I', data, 4)
        self.assertEqual((version, scale, count), (2, 4, manifest['elements']))
        names = {data[24 + 56 * i:48 + 56 * i].split(b'\0', 1)[0].decode() for i in range(count)}
        self.assertTrue(set(hud_assets.LABELS) | {'tacho', 'spr_4', 'spr_5', 'white', 'aa_line', 'aa_disc'} <= names)
        self.assertFalse({'spr_0', 'spr_1', 'spr_2', 'spr_3'} & names)   # one source: the front-end pack's lights
        self.assertIn('f3c2_48', names)                                    # TOTAL / LAP TIME / BEST LAP's face and ramp
        # The radar walls of the track in metres (256 units each).
        o = 24 + 56 * count
        self.assertEqual(struct.unpack_from('<I', data, o)[0], 1)
        self.assertEqual(data[o + 4:o + 12].split(b'\0')[0], b'MAP1')
        segs = np.frombuffer(data[o + 16:], '<f4').reshape(-1, 4)
        self.assertEqual(segs.tolist(), [[0.0, 0.0, 10.0, 0.0], [10.0, 0.0, 10.0, 20.0]])

    def test_explicit_track_names_preserve_the_legacy_table_and_atlas(self):
        legacy = hud_assets.generate(self.extract, self.out, cpu=True)
        args = ['hud_assets.py', '--extract', str(self.extract), '--track', 'MAP1', '--out', str(self.out),
                '--cpu-upscale', '--per-track']
        with mock.patch.object(sys, 'argv', args), mock.patch('builtins.print'):
            self.assertEqual(hud_assets.main(), 0)
        self.assertEqual(hud_assets.validate(self.out), legacy)
        named = hud_assets.validate(self.out, 'MAP1', per_track=True)
        self.assertEqual(named['sources'], legacy['sources'])
        for suffix in ('.png', '.bin'):
            self.assertEqual((self.out/('MAP1_hud' + suffix)).read_bytes(), (self.out/('GAME_hud' + suffix)).read_bytes())

    def test_two_tracks_share_game_members_but_use_their_own_palette_and_walls(self):
        write_track(self.extract, 'MAP2', [(-512, 0, 768, 128)], 11)
        first = hud_assets.generate(self.extract, self.out, 'MAP1', per_track=True, cpu=True)
        second = hud_assets.generate(self.extract, self.out, 'MAP2', cpu=True)
        self.assertEqual(hud_assets.validate(self.out, 'MAP1', per_track=True), first)
        self.assertEqual(hud_assets.validate(self.out, 'MAP2', per_track=True), second)
        self.assertEqual(second['sources'], first['sources'][:-2] + ['MAP2H/MAP2.COL', 'MAP2H/MAP2.MMP'])
        self.assertEqual(second['radar_walls'], [dict(track='MAP2', segments=1)])
        self.assertEqual(second['atlas']['file'], 'MAP2_hud.png')
        self.assertEqual(second['table'], 'MAP2_hud.bin')
        table = (self.out/'MAP2_hud.bin').read_bytes()
        self.assertEqual(struct.unpack_from('<I8sI4f', table, 24 + 56 * second['elements']),
                         (1, b'MAP2\0\0\0\0', 1, -2., 0., 3., 0.5))
        palette = scrspr.load_palette(str(self.extract/'MAP2H/MAP2.COL'))
        # A pixel in the middle of the invented solid label retains the selected track's colour.
        x, y, w, h = struct.unpack_from('<4i', table, 24 + 40)
        with Image.open(self.out/'MAP2_hud.png') as im:
            self.assertEqual(im.getpixel((x + w // 2, y + h // 2)), (*palette[17], 255))
        with self.assertRaises(FileExistsError):
            hud_assets.generate(self.extract, self.out, 'MAP2', per_track=True, cpu=True)

    def test_rejects_mismatched_metadata_and_radar_even_with_fresh_hashes(self):
        manifest = write_minimal_hud(self.out, track='MAP2')
        path = self.out/'MAP2_hud.json'
        for change in (dict(track='MAP1'), dict(sources=hud_assets.REQUIRED), dict(table='MAP1_hud.bin'),
                       dict(atlas=dict(manifest['atlas'], file='MAP1_hud.png')),
                       dict(radar_walls=[dict(track='MAP2', segments=3)])):
            with self.subTest(field=next(iter(change))), self.assertRaises(hud_assets.FormatError):
                path.write_text(json.dumps(dict(manifest, **change)))
                hud_assets.validate(self.out, 'MAP2')
        binary = self.out/'MAP2_hud.bin'
        table = bytearray(binary.read_bytes())
        offset = 24 + 56 * manifest['elements']
        table[offset + 4:offset + 8] = b'MAP1'
        for damaged in (table, table[:offset + 8]):
            binary.write_bytes(damaged)
            manifest['files'][1].update(sha256=hud_assets.digest(binary), size=len(damaged))
            path.write_text(json.dumps(manifest))
            with self.assertRaises(hud_assets.FormatError):
                hud_assets.validate(self.out, 'MAP2')

    def test_bad_track_and_missing_or_empty_radar_fail_before_writing(self):
        for name in ('MAP0', 'MAP7', '../MAP1', 'MAP1_reverse'):
            with self.subTest(track=name), self.assertRaises(hud_assets.FormatError):
                hud_assets.generate(self.extract, self.out, name, cpu=True)
        write_track(self.extract, 'MAP6', [], 3)
        with self.assertRaisesRegex(hud_assets.FormatError, 'No radar walls'):
            hud_assets.generate(self.extract, self.out, 'MAP6', cpu=True)
        (self.extract/'MAP6H/MAP6.MMP').unlink()
        with self.assertRaisesRegex(ValueError, 'MAP6.MMP'):
            hud_assets.generate(self.extract, self.out, 'MAP6', cpu=True)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_glyphs_are_scale4x_in_their_ramp(self):
        hud_assets.generate(self.extract, self.out, cpu=True)
        data = (self.out/'GAME_hud.bin').read_bytes()
        count = struct.unpack_from('<I', data, 20)[0]
        atlas = np.asarray(Image.open(self.out/'GAME_hud.png').convert('RGBA'))
        pal = scrspr.load_palette(str(self.extract/'MAP1H/MAP1.COL'))
        for i in range(count):
            o = 24 + 56 * i
            if data[o:o + 24].split(b'\0', 1)[0] != b'f3c2_48':
                continue
            ax, ay, aw, ah = struct.unpack_from('<4i', data, o + 40)
            cell = atlas[ay:ay + ah, ax:ax + aw]
            self.assertEqual((aw, ah), (16, 16))
            # Binary coverage, every covered texel exactly a colour of ramp 2 (no blur between shades), the shape scale4x's.
            self.assertTrue(set(np.unique(cell[..., 3]).tolist()) <= {0, 255})
            ramp = {tuple(c) for c in pal[32:48].tolist()}
            self.assertTrue(all(tuple(c) in ramp for c in cell[cell[..., 3] == 255][:, :3].tolist()))
            glyph = np.array([[0, 5, 15, 5], [5, 15, 0, 15], [15, 0, 0, 15], [5, 15, 15, 5]], np.uint8)
            import s1_frontend
            self.assertTrue(((cell[..., 3] == 255) == (s1_frontend.scale4x(glyph) > 0)).all())
            return
        self.fail('no f3c2_48 glyph')

    def test_deterministic(self):
        hud_assets.generate(self.extract, self.out, cpu=True)
        other = self.root/'other'
        other.mkdir()
        hud_assets.generate(self.extract, other, cpu=True)
        for name in ('GAME_hud.png', 'GAME_hud.bin', 'GAME_hud.json'):
            self.assertEqual((self.out/name).read_bytes(), (other/name).read_bytes(), name)

    def test_changed_or_incomplete_sets_are_refused(self):
        hud_assets.generate(self.extract, self.out, cpu=True)
        png = (self.out/'GAME_hud.png').read_bytes()
        (self.out/'GAME_hud.png').write_bytes(png + b'x')
        with self.assertRaises(hud_assets.FormatError):
            hud_assets.validate(self.out)
        (self.out/'GAME_hud.png').write_bytes(png)
        manifest = json.loads((self.out/'GAME_hud.json').read_text())
        manifest['format'] = 'other'
        (self.out/'GAME_hud.json').write_text(json.dumps(manifest))
        with self.assertRaises(hud_assets.FormatError):
            hud_assets.validate(self.out)

    def test_refuses_existing_outputs_missing_members_and_network_without_runner(self):
        hud_assets.generate(self.extract, self.out, cpu=True)
        with self.assertRaises(FileExistsError):
            hud_assets.generate(self.extract, self.out, cpu=True)
        fresh = self.root/'fresh'
        fresh.mkdir()
        with self.assertRaisesRegex(ValueError, 'guarded inference runner'):
            hud_assets.generate(self.extract, fresh)
        (self.extract/'GAME/IMPRES_H.PKC').unlink()
        with self.assertRaises(ValueError):
            hud_assets.generate(self.extract, fresh, cpu=True)

    def test_network_runner_gets_one_inference_and_is_recorded(self):
        calls = []

        def runner(root, model, source, destination):
            calls.append((root, model))
            for p in Path(source).iterdir():
                with Image.open(p) as im:
                    im.resize((im.width * 4, im.height * 4), Image.NEAREST).save(Path(destination)/p.name)
        manifest = hud_assets.generate(self.extract, self.out, runner=runner, root='res', model='m', identity={'backend': 'x'})
        self.assertEqual(calls, [('res', 'm')])
        self.assertEqual(manifest['methods']['pictures'], 'realesrgan-x4')
        self.assertEqual(manifest['upscaler'], {'backend': 'x'})


if __name__ == '__main__':
    unittest.main()
