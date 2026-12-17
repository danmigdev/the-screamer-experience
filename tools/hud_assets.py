r"""The original race screen's HUD art (S1-072 increment 5b), generated locally from the user's files.

    python -I -B tools/hud_assets.py --extract EXTRACTION --track MAP1 --out CONTENT_DIR [--per-track] [--cpu-upscale]
                                     [--upscayl RESOURCES --model NAME]
    python tools/hud_assets.py --game DIR --palette COL --out STEM --nearest     (development: no network)

The first form reads the shared race-screen members of GAME and a circuit's palette and radar walls from MAPnH.
Use --track MAP1 through MAP6. The files are named after the track, for example MAP2_hud.bin. For compatibility
MAP1 writes GAME_hud.* by default. Pass --per-track to write MAP1_hud.* in a directory with several circuits.

    *_hud.png   the HD atlas (x4, RGBA)
    *_hud.bin   its element table and the track's radar walls ('SHUD' v2, below)
    *_hud.json  the manifest (format tse-s1-hud v1) with methods, elements, files and SHA256 hashes

Elements:
    lbl_*         the labels of IMPLET_H (LAP, POSITION, TOTAL, LAP TIME, BEST LAP)
    tacho         IMPRES_H, the outside-view rev counter with the km/h and GEAR windows
    fFcC_N        glyph N (character code) of face F of GAMEH.FNT in race-palette ramp C (the race screen's uses)
    spr_N         sprite N of GAMEH.SPR: 4 the radar's arrow, 5 its dot
    white, aa_line, aa_disc   generated helpers (solid fill, antialiased line profile, dot)

One source per element: the race screen's big font (GAMEH.FNT face 0) and the start lights (GAMEH.SPR 0-3) are the
front-end pack's (tools/s1_frontend.py --race-screen), not repeated here.

Methods (recorded in the manifest): the pictures and sprites through the recipe's network, Real-ESRGAN x4 by default
(colour with the colours bled into the transparent texels, the coverage mask upscaled on its own and made a crisp alpha),
or explicitly bicubic x4 (--cpu-upscale, never an automatic fallback); the glyphs by 'scale4x' (Scale2x twice on the
shades, then the ramp: every glyph edge sharp and every colour exact), the method of every font of the local generation.
The radar walls are the track's MMP wall list (scrspr.read_mmp_walls) in metres.

*_hud.bin ('SHUD' v2): u32 magic, version, scale, atlas width, atlas height, count; then per element: char name[24],
i32 ox, oy, ow, oh (placement in original 640x400 pixels: screen position for pictures, (dx, dy) for sprites, 0 for
glyphs; original size), i32 ax, ay, aw, ah (rectangle in the atlas). Then the radar walls: u32 track count; per track
char name[8] ("MAP1"), u32 segment count, segments as f32 x0, z0, x1, z1 in metres (256 units = 1 m, the engine's
world axes). Everything is derived from the user's own files and stays local; nothing here is committed or distributed.

The development form (--nearest) writes a pixel-replicated atlas from an extraction folder (tests without the network).
"""
import hashlib
import json
import os
from pathlib import Path
import struct
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s1_frontend as fe  # noqa: E402  (the shared upscaling, packing and pixel-art methods)
import scrspr  # noqa: E402

FORMAT, VERSION = 'tse-s1-hud', 1
SCALE = 4
GUTTER = 4        # original pixels of transparent context around each element
SHEET_W = 1024    # original pixels
STEM = 'GAME_hud'
# (face, ramp) pairs the race screen draws (measured on the original's frames: LAP n 1/5 and N 4/5, POSITION 1/5, TOTAL /
# LAP TIME / BEST LAP 3/2, km/h 2/7, gear 2/1, the checkpoint clock 6/2).
FONT_USES = [(1, 5), (4, 5), (3, 2), (2, 7), (2, 1), (6, 2)]
SPRITES = [4, 5]
LABELS = ['lbl_lap', 'lbl_position', 'lbl_total', 'lbl_laptime', 'lbl_bestlap']
GAME_MEMBERS = ['GAME/IMPLET_H.PKC', 'GAME/IMPRES_H.PKC', 'GAME/GAMEH.FNT', 'GAME/GAMEH.SPR']
TRACKS = tuple('MAP%d' % n for n in range(1, 7))


class FormatError(ValueError):
    pass


def check_track(track):
    if track not in TRACKS:
        raise FormatError('Expected an S1 track from MAP1 to MAP6')


def stem_for(track, per_track=False):
    check_track(track)
    return STEM if track == 'MAP1' and not per_track else track + '_hud'


def required_for(track):
    """The recipe inventories the shared members followed by the palette and radar map."""
    check_track(track)
    return GAME_MEMBERS + [f'{track}H/{track}.COL', f'{track}H/{track}.MMP']


REQUIRED = required_for('MAP1')


def split_labels(rgba):
    """Bounding boxes of the label words of IMPLET (bands split at gaps > 4 px, words at gaps > 12 px)."""
    mask = rgba[..., 3] > 0
    rows = np.nonzero(mask.any(axis=1))[0]
    if not len(rows):
        raise FormatError('IMPLET_H has no labels')
    bands, start = [], rows[0]
    for a, b in zip(rows[:-1], rows[1:]):
        if b - a > 4:
            bands.append((start, a))
            start = b
    bands.append((start, rows[-1]))
    boxes = []
    for y0, y1 in bands:
        cols = np.nonzero(mask[y0:y1 + 1].any(axis=0))[0]
        x0 = cols[0]
        for a, b in zip(cols[:-1], cols[1:]):
            if b - a > 12:
                boxes.append((x0, y0, a + 1, y1 + 1))
                x0 = b
        boxes.append((x0, y0, cols[-1] + 1, y1 + 1))
    return boxes


def collect(game, pal, sprites=SPRITES):
    """-> list of element dicts: name, kind ('picture' | 'sprite' | 'glyph'), rgba (original pixels), ox, oy; glyphs also
    their shades and ramp."""
    items = []
    lab, lmask = scrspr.read_pkc(os.path.join(game, 'IMPLET_H.PKC'))
    lab = scrspr.to_rgba(lab, pal, lmask)
    boxes = sorted(split_labels(lab), key=lambda b: (b[1], b[0]))   # reading order: LAP, POSITION; TOTAL, LAP TIME, BEST LAP
    if len(boxes) != len(LABELS):
        raise FormatError('IMPLET_H: expected %d labels, found %d' % (len(LABELS), len(boxes)))
    for name, (x0, y0, x1, y1) in zip(LABELS, boxes):
        items.append(dict(name=name, kind='picture', rgba=lab[y0:y1, x0:x1], ox=int(x0), oy=int(y0)))
    tac, tmask = scrspr.read_pkc(os.path.join(game, 'IMPRES_H.PKC'))
    tac = scrspr.to_rgba(tac, pal, tmask)
    ys, xs = np.nonzero(tmask)
    if not len(ys):
        raise FormatError('IMPRES_H is empty')
    items.append(dict(name='tacho', kind='picture', rgba=tac[ys.min():ys.max() + 1, xs.min():xs.max() + 1],
                      ox=int(xs.min()), oy=int(ys.min())))
    fonts = scrspr.read_fnt(os.path.join(game, 'GAMEH.FNT'))
    for f, c in FONT_USES:
        if f >= len(fonts):
            raise FormatError('GAMEH.FNT has too few faces')
        fnt = fonts[f]
        for k, sh in enumerate(fnt['chars']):
            if sh.max(initial=0) > 15:
                raise FormatError('Invalid glyph shade')
            items.append(dict(name='f%dc%d_%d' % (f, c, fnt['first'] + k), kind='glyph', rgba=scrspr.font_rgba(sh, pal, c),
                              shades=sh, ramp=c, ox=0, oy=0))
    spr = scrspr.read_spr(os.path.join(game, 'GAMEH.SPR'))
    for k in sprites:
        if k >= len(spr):
            raise FormatError('GAMEH.SPR has too few sprites')
        s = spr[k]
        items.append(dict(name='spr_%d' % k, kind='sprite', rgba=scrspr.to_rgba(s['idx'], pal), ox=int(s['dx']), oy=int(s['dy'])))
    return items


def helpers():
    """Generated HD elements: solid white, an antialiased line profile, a soft dot."""
    white = np.full((16, 16, 4), 255, np.uint8)
    u = (np.arange(64) + 0.5) / 64.0
    prof = np.clip((0.5 - np.abs(u - 0.5)) / 0.18, 0.0, 1.0)  # ramps over the outer 18 % per side
    line = np.full((8, 64, 4), 255, np.uint8)
    line[..., 3] = (prof[None, :] * 255 + 0.5).astype(np.uint8)
    yy, xx = np.mgrid[0:64, 0:64]
    r = np.hypot(xx + 0.5 - 32, yy + 0.5 - 32) / 32.0
    disc = np.full((64, 64, 4), 255, np.uint8)
    disc[..., 3] = (np.clip((1.0 - r) / 0.2, 0, 1) * 255 + 0.5).astype(np.uint8)
    return [('white', white), ('aa_line', line), ('aa_disc', disc)]


def sheet(items):
    """The packed source sheet (original resolution): bled colour and coverage mask; sets each item's 'pos'."""
    sizes = [(it['rgba'].shape[1] + 2 * GUTTER, it['rgba'].shape[0] + 2 * GUTTER) for it in items]
    pos, height = fe.pack(sizes, SHEET_W)
    height = max(4, (height + 3) & ~3)
    rgb = np.zeros((height, SHEET_W, 3), np.uint8)
    mask = np.zeros((height, SHEET_W), np.uint8)
    for it, (x, y) in zip(items, pos):
        im = it['rgba']
        h, w = im.shape[:2]
        cell = np.zeros((h + 2 * GUTTER, w + 2 * GUTTER, 3), np.uint8)
        known = np.zeros(cell.shape[:2], bool)
        cell[GUTTER:GUTTER + h, GUTTER:GUTTER + w] = im[..., :3]
        known[GUTTER:GUTTER + h, GUTTER:GUTTER + w] = im[..., 3] > 0
        rgb[y:y + h + 2 * GUTTER, x:x + w + 2 * GUTTER] = np.clip(fe.bleed(cell, known) + 0.5, 0, 255).astype(np.uint8)
        mask[y + GUTTER:y + GUTTER + h, x + GUTTER:x + GUTTER + w] = np.where(im[..., 3] > 0, 255, 0)
        it['pos'] = (x, y)
    return rgb, mask


def glyph_scale4x(atlas, it, pal):
    """A glyph cell drawn by 'scale4x' of its shades through its ramp, binary coverage, colours bled into its gutter."""
    x, y = it['pos']
    x0, y0 = (x + GUTTER) * SCALE, (y + GUTTER) * SCALE
    sh = fe.scale4x(it['shades'])
    g0 = GUTTER * SCALE
    rgb = pal[(it['ramp'] * 16 + sh.astype(np.int32)) & 255]
    cell = np.zeros((sh.shape[0] + 2 * g0, sh.shape[1] + 2 * g0, 3), np.uint8)
    known = np.zeros(cell.shape[:2], bool)
    cell[g0:-g0, g0:-g0] = rgb
    known[g0:-g0, g0:-g0] = sh > 0
    atlas[y0 - g0:y0 + sh.shape[0] + g0, x0 - g0:x0 + sh.shape[1] + g0, :3] = \
        np.clip(fe.bleed(cell, known, g0 + 2) + 0.5, 0, 255).astype(np.uint8)
    atlas[y0 - g0:y0 + sh.shape[0] + g0, x0 - g0:x0 + sh.shape[1] + g0, 3] = 0
    atlas[y0:y0 + sh.shape[0], x0:x0 + sh.shape[1], 3] = np.where(sh > 0, 255, 0)


def build(items, up_rgb, up_mask, sheet_h, pal, scale4x_glyphs):
    """The final atlas (RGBA) and its element records."""
    alpha = fe.crisp_alpha(up_mask)
    extra = helpers()
    extra_h = max(e.shape[0] for _, e in extra) + 8
    H, W = sheet_h * SCALE + extra_h, SHEET_W * SCALE
    atlas = np.zeros((H, W, 4), np.uint8)
    atlas[:sheet_h * SCALE, :, :3] = up_rgb
    atlas[:sheet_h * SCALE, :, 3] = alpha
    if scale4x_glyphs:
        for it in items:
            if it['kind'] == 'glyph' and it['shades'].shape[1] > 0:
                glyph_scale4x(atlas, it, pal)
    records = []
    for it in items:
        x, y = it['pos']
        h, w = it['rgba'].shape[:2]
        records.append((it['name'], it['ox'], it['oy'], w, h, (x + GUTTER) * SCALE, (y + GUTTER) * SCALE, w * SCALE, h * SCALE))
    x = 0
    for name, e in extra:
        h, w = e.shape[:2]
        atlas[sheet_h * SCALE + 4:sheet_h * SCALE + 4 + h, x + 4:x + 4 + w] = e
        records.append((name, 0, 0, w // SCALE, h // SCALE, x + 4, sheet_h * SCALE + 4, w, h))
        x += w + 8
    return atlas, records


def write_bin(path, atlas, records, radar, mode='xb'):
    H, W = atlas.shape[:2]
    with open(path, mode) as f:
        f.write(b'SHUD' + struct.pack('<5I', 2, SCALE, W, H, len(records)))
        for name, *v in records:
            f.write(name.encode('ascii')[:23].ljust(24, b'\0') + struct.pack('<8i', *v))
        f.write(struct.pack('<I', len(radar)))
        for track, segs in radar:
            f.write(track.encode('ascii')[:7].ljust(8, b'\0') + struct.pack('<I', len(segs)))
            f.write(np.asarray(segs, '<f4').tobytes())


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def generate(extract, out, track='MAP1', *, per_track=False, runner=None, root=None, model=None, cpu=False, identity=None):
    """Generate a new atlas, table and manifest beside the selected track in an existing directory."""
    extract, out = Path(extract), Path(out)
    stem = stem_for(track, per_track)
    sources = required_for(track)
    palette, wall_map = sources[-2:]
    if not cpu and runner is None:
        raise ValueError('Real-ESRGAN generation requires the guarded inference runner; no CPU fallback')
    for suffix in ('.png', '.bin', '.json'):
        if (out/(stem + suffix)).exists():
            raise FileExistsError('The HUD outputs must be new')
    for name in sources:
        fe.read_member(extract, name)
    pal = fe.vga_palette(fe.read_member(extract, palette))
    try:
        items = collect(str(extract/'GAME'), pal)
        walls = scrspr.read_mmp_walls(str(extract/wall_map))
    except (struct.error, IndexError) as error:
        raise FormatError('Unreadable HUD member: %s' % error)
    if not walls:
        raise FormatError('No radar walls in ' + wall_map)
    radar = [(track, np.asarray(walls, np.float32).reshape(-1, 4) / 256.0)]
    rgb, mask = sheet(items)
    up = fe.Upscaler(runner, root, model, cpu)
    up.add('hud_rgb', rgb)
    up.add('hud_mask', mask)
    up.run()
    atlas, records = build(items, up.outputs['hud_rgb'], up.outputs['hud_mask'], rgb.shape[0], pal, True)
    png, binary = out/(stem + '.png'), out/(stem + '.bin')
    with open(png, 'xb') as f:
        Image.fromarray(atlas, 'RGBA').save(f, format='PNG', compress_level=6)
    write_bin(binary, atlas, records, radar)
    network = 'cpu-bicubic-x4' if cpu else 'realesrgan-x4'
    manifest = dict(format=FORMAT, version=VERSION, scale=SCALE, track=track,
                    methods=dict(pictures=network, sprites=network, fonts='scale4x', radar_walls='mmp-wall-list'),
                    upscaler=identity, atlas=dict(file=png.name, width=int(atlas.shape[1]), height=int(atlas.shape[0])),
                    table=binary.name, elements=len(records),
                    pictures=[r[0] for r in records if not r[0].startswith(('f', 'spr_')) and r[0] not in ('white', 'aa_line', 'aa_disc')],
                    sprites=['GAMEH.SPR/%d' % k for k in SPRITES], fonts=[['GAMEH.FNT/%d' % f, c] for f, c in FONT_USES],
                    radar_walls=[dict(track=t, segments=int(len(s))) for t, s in radar],
                    sources=sources,
                    files=[dict(path=p.name, size=p.stat().st_size, sha256=digest(p)) for p in (png, binary)])
    with open(out/(stem + '.json'), 'x', encoding='utf-8') as f:
        json.dump(manifest, f, sort_keys=True, indent=1)
        f.write('\n')
    return manifest


def validate(directory, track='MAP1', *, per_track=False):
    """Checks a generated HUD set against its manifest (format, files and hashes, the table's header, every rectangle
    inside the atlas, the radar walls). Returns the manifest."""
    directory = Path(directory)
    stem = stem_for(track, per_track)
    manifest = json.loads((directory/(stem + '.json')).read_text(encoding='utf-8'))
    if (not isinstance(manifest, dict) or manifest.get('format') != FORMAT or manifest.get('version') != VERSION
            or manifest.get('scale') != SCALE):
        raise FormatError('Unsupported HUD art')
    if manifest.get('track') != track or manifest.get('sources') != required_for(track):
        raise FormatError('HUD track or source members differ from ' + track)
    atlas, files = manifest.get('atlas'), manifest.get('files')
    if (not isinstance(atlas, dict) or atlas.get('file') != stem + '.png' or manifest.get('table') != stem + '.bin'
            or not isinstance(files, list) or len(files) != 2 or not all(isinstance(row, dict) for row in files)
            or not all(isinstance(row.get('path'), str) for row in files)
            or {row['path'] for row in files} != {stem + '.png', stem + '.bin'}):
        raise FormatError('The HUD manifest must name exactly its atlas and table')
    for row in files:
        path = directory/row['path']
        if not path.is_file() or path.stat().st_size != row.get('size') or digest(path) != row.get('sha256'):
            raise FormatError('HUD file missing or changed: ' + row['path'])
    data = (directory/(stem + '.bin')).read_bytes()
    if len(data) < 24 or data[:4] != b'SHUD':
        raise FormatError('Not a HUD table')
    version, scale, w, h, count = struct.unpack_from('<5I', data, 4)
    if (version != 2 or scale != SCALE or not 0 < count <= 4096 or count != manifest.get('elements')
            or len(data) < 24 + 56 * count + 16):
        raise FormatError('Unsupported HUD table')
    with Image.open(directory/(stem + '.png')) as im:
        if im.size != (w, h) or (w, h) != (atlas.get('width'), atlas.get('height')):
            raise FormatError('HUD atlas size differs from its table')
    names = set()
    for i in range(count):
        o = 24 + 56 * i
        names.add(data[o:o + 24].split(b'\0', 1)[0].decode('ascii'))
        ow = struct.unpack_from('<i', data, o + 32)[0]
        ax, ay, aw, ah = struct.unpack_from('<4i', data, o + 40)
        # A blank glyph (no texel: its advance only) has an empty rectangle; every other one lies inside the atlas.
        if ax < 0 or ay < 0 or aw < 0 or ah <= 0 or ax + aw > w or ay + ah > h or (aw == 0) != (ow == 0):
            raise FormatError('HUD atlas rectangle outside the atlas')
    if not set(LABELS + ['tacho', 'white', 'aa_line'] + ['spr_%d' % k for k in SPRITES]) <= names:
        raise FormatError('HUD art incomplete')
    if any(n in names for n in ('spr_0', 'spr_1', 'spr_2', 'spr_3')):
        raise FormatError('The start lights belong to the front-end pack')
    o = 24 + 56 * count
    tracks, name, segs = struct.unpack_from('<I8sI', data, o)
    if tracks != 1:
        raise FormatError('The HUD table must hold the radar walls of its one track')
    if (name != track.encode('ascii').ljust(8, b'\0') or len(data) != o + 16 + 16 * segs or not segs
            or manifest.get('radar_walls') != [dict(track=track, segments=segs)]):
        raise FormatError('HUD radar walls missing or malformed')
    return manifest


def develop(game, palette, stem):
    """The development atlas: pixel-replicated, the start lights included (the remaster's own races draw them)."""
    pal = scrspr.load_palette(palette)
    items = collect(game, pal, sprites=[0, 1, 2, 3, 4, 5])
    rgb, mask = sheet(items)
    big = lambda a: np.asarray(Image.fromarray(a).resize((a.shape[1] * SCALE, a.shape[0] * SCALE), Image.NEAREST))
    atlas, records = build(items, big(rgb), big(mask), rgb.shape[0], pal, False)
    extract = os.path.dirname(os.path.normpath(game))
    radar = []
    for n in range(1, 10):
        for suffix in ('H', 'L'):
            path = os.path.join(extract, 'MAP%d%s' % (n, suffix), 'MAP%d.MMP' % n)
            if os.path.exists(path):
                radar.append(('MAP%d' % n, np.asarray(scrspr.read_mmp_walls(path), np.float32).reshape(-1, 4) / 256.0))
                break
    Image.fromarray(atlas, 'RGBA').save(stem + '.png', compress_level=3)
    write_bin(stem + '.bin', atlas, records, radar, mode='wb')
    print('%s.png: %dx%d, %d elements; radar walls: %s' % (stem, atlas.shape[1], atlas.shape[0], len(records),
                                                          ', '.join('%s %d' % (t, len(s)) for t, s in radar) or 'none'))


def main(*, upscale_runner=None, upscaler_identity=None):
    args = sys.argv[1:]
    if '-h' in args or '--help' in args:
        print(__doc__)
        return 0

    def option(name, default=None):
        return args[args.index(name) + 1] if name in args else default

    if '--nearest' in args:
        develop(option('--game', os.path.join(scrspr.ROOT, 'work', 'extract', 'GAME')),
                option('--palette', os.path.join(scrspr.ROOT, 'work', 'extract', 'MAP1H', 'MAP1.COL')),
                option('--out', os.path.join(scrspr.ROOT, 'work', STEM)))
        return 0
    extract, out, track = option('--extract'), option('--out'), option('--track', 'MAP1')
    cpu = '--cpu-upscale' in args
    if not extract or not out:
        raise SystemExit(__doc__)
    if cpu and ('--upscayl' in args or '--model' in args or upscale_runner is not None):
        raise SystemExit('--cpu-upscale cannot be combined with a network model or runner')
    if not cpu and upscale_runner is None:
        raise SystemExit('The default Real-ESRGAN method runs only through the guarded local generation worker; '
                         'select --cpu-upscale explicitly for the CPU alternative')
    manifest = generate(extract, out, track, per_track='--per-track' in args,
                        runner=upscale_runner, root=option('--upscayl'), model=option('--model'),
                        cpu=cpu, identity=upscaler_identity)
    print('S1 HUD art: %d elements, atlas %dx%d, %d radar walls' % (manifest['elements'], manifest['atlas']['width'],
                                                                 manifest['atlas']['height'], manifest['radar_walls'][0]['segments']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
