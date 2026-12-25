r"""Front-end assets of Screamer 1 (S1-072, increment 0), generated locally from the user's files.

    python -I -B tools/s1_frontend.py --extract EXTRACTION --out NEW_DIR [--cpu-upscale]
                                      [--upscayl RESOURCES --model NAME] [--letter-marks scale4x]
                                      [--race-screen gameh]
    python -I -B tools/s1_frontend.py preview PACK_DIR NEW_PREVIEW_DIR

EXTRACTION is the local generation's safe extraction: one folder per archive (GRAF, MENU, LOCAL,
GEN, SOUND, MUSIC and MAP1H, for the track palette of the attract sequence). The output directory
must not exist. Nothing here is committed or distributed: it is derived from the user's own files.

Writes (all names relative to the pack manifest, S1_frontend.json, format tse-s1-frontend v1):

    S1FE_atlas.png     HD 2D atlas (x4, RGBA): the logos (LOGOH.SPR), the menu sprites (MENUH.SPR)
                       in their screen palette, and the glyphs of ATTRH.FNT and MENUH.FNT as SHADES:
                       grey = shade / 15 in RGB, alpha = coverage. The overlay colours a glyph through
                       a 16-entry ramp of a palette (index = colour * 16 + shade), so one shade atlas
                       serves every text colour of every screen.
    S1FE_pic_<NAME>.png       each full-screen picture (MENU1-4H, LOAD1-6H, CHAMP0-7H, NETH) x4, RGB
    S1FE_pic_<NAME>_ext.png   its side extension at the original resolution: the picture's own edge
                              columns mirrored outward, progressively blurred and darkened, 256 texels
                              per side (enough to fill 2.4:1 at the picture's 4:3 display aspect); the
                              left band first (outer edge at x = 0), then the right band (seam first).
    S1FE_menu.smnu     the menu 3D objects (ALETTER, AAUTO00-06, ASHADOW, AMAP1-6) in the engine's vertex
                       layout ('SMNU' v1, below), with the MENU.MLB textures they use repacked into a compact
                       atlas in the palette of the screen that shows them (the letter cubes: the menu pages;
                       the cars: the car page; the maquettes: the track page).
    S1FE_menu_hd.bin / .png   their HD texture pack ('SCHD' v2, the layout of tools/hd_textures.py).
    text/*.TXT  tables/*.DTR  tables/*.SPL  sound/*.RAW  music/*   extracted members, read at run time.

'SMNU' v1 (little endian): char magic[4], u32 version (1), objectCount, partCount, vertexCount,
indexCount, atlasWidth (256), atlasHeight; objects (64 bytes): char name[32], u32 firstPart,
partCount, variants, sourceVertices, sourceFaces, triangles, f32 radius (m), u32 reserved; parts (64
bytes): char name[32], u32 object, variant, indexStart, indexCount, f32 offset[3] (block position, m),
u32 flags (the block's flags); vertices (48 bytes, src/Scene.h Vertex: position in metres, the face
normal, uv = the original 0..255 material coordinates, colour, pattern 0 flat / 5 opaque / 6 colour 0
transparent (+ bit 15 for the reflection material), texBase, texSize); u32 indices; atlas RGBA8.
A variant is a texture-frame choice: the letter cube has one per character frame (76; variant =
character code - 32), the cars one per paint job (frames 0 and 4); every part belongs to one variant. Vertices are in the
object's own space (block position added), Y up, 256 units = 1 m, faces keep their original winding.

The HD method per kind is recorded in the manifest: Real-ESRGAN x4 by default (sprites, pictures,
menu textures: colour with bled transparent texels and the coverage mask upscaled separately); the
font shades by the explicit pixel-art method 'scale4x' (Scale2x applied twice to the shade indices):
it keeps every glyph edge sharp and every shade exact, which the network blurs at these sizes (see
docs/LOCAL_GENERATION.md). --cpu-upscale is the explicit CPU alternative: bicubic x4 instead of the
network, never an automatic fallback.

--letter-marks scale4x (S1-072 increment 3b; recipes Real-ESRGAN v8 / CPU v9 select it explicitly, recorded in the
manifest as methods.menu_letter_marks): the isolated small marks of the letter cube's character frames (the full stop,
the colon's and semicolon's dots, the dots of ! and ?, quote ticks: 8-connected parts of a glyph of at most 28 texels
in a box of at most 7 x 5) are enlarged by 'scale4x' on the frame's own texels, over the network's (or bicubic)
enlargement of the blank cube around them. The network draws such a dot of the dim face as a bright ring with a dark
centre and rounds the bright one into a disc, where the original shows square dots; the rest of every frame keeps the
selected method. Without the option (the historical recipes) the frames are left as the network made them.

--race-screen gameh (S1-072 increment 5a; recipes Real-ESRGAN v9 / CPU v10 select it explicitly, recorded in the manifest
as methods.race_screen): the race screen's own art that the S1 races of the front end draw, from the user's GFX/GAME.DAT
(extraction folder GAME): the big font of the end screen and of PLAY AGAIN? (GAMEH.FNT/0, as shades like every font:
scale4x) and the start lights (GAMEH.SPR/0-3: off, one red, two red, green; in the race palette MAP1.COL, through the
selected sprite method). Without the option (the historical recipes) the pack has neither.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scr3d  # noqa: E402
import scrspr  # noqa: E402

FORMAT, VERSION = 'tse-s1-frontend', 1
MANIFEST = 'S1_frontend.json'
SCALE = 4
GUTTER = 4            # original texels of transparent context around each atlas element
SHEET_W = 1024        # original texels
EXTENSION = 256       # side-extension texels per side (original resolution)
EXTENSION_ASPECT = 2.4
PICTURES = ['MENU1H', 'MENU2H', 'MENU3H', 'MENU4H', 'LOAD1H', 'LOAD2H', 'LOAD3H', 'LOAD4H', 'LOAD5H', 'LOAD6H',
            'CHAMP0H', 'CHAMP1H', 'CHAMP2H', 'CHAMP3H', 'CHAMP4H', 'CHAMP5H', 'CHAMP6H', 'CHAMP7H', 'NETH']
FONTS = ['ATTRH', 'MENUH']
TEXTS = ['ATTR.TXT', 'CARDAT.TXT', 'CHAMP.TXT', 'GAME.TXT', 'MENU.TXT', 'SCORE.TXT', 'TRACKDAT.TXT']
MENU_OBJECTS = ['ALETTER'] + ['AAUTO%02d' % k for k in range(7)] + ['ASHADOW'] + ['AMAP%d' % k for k in range(1, 7)]
# Screen palette of each sprite bank (checked against the original's screens): the logos come over
# the attract race (the track palette; the six tracks agree on the logos' colours), the menu sprites
# use the menu pages' palette; the car side views (MENUH.SPR 16-28) the 3D objects' palette, which
# equals the track palettes on their colours (the screen that shows them is to be confirmed).
SPRITE_PALETTES = {'LOGOH': lambda k: 'MAP1.COL', 'MENUH': lambda k: 'MENU.COL' if k >= 16 else 'MENU1H.PCX',
                   'GAMEH': lambda k: 'MAP1.COL'}   # the race screen's sprites: the race palette
SPRITE_ROLES = {'LOGOH': lambda k: ('logo_virgin', 'logo_graffiti', 'logo_screamer')[k] if k < 3 else 'sprite',
                'MENUH': lambda k: ('arrow' if k < 4 else 'bar' if k < 14 else 'logo_screamer_band' if k == 14
                                    else 'logo_screamer' if k == 15 else 'car_side_view'),
                'GAMEH': lambda k: 'start_light' if k < 4 else 'stereo_button'}
REQUIRED = (['GRAF/%s.PCX' % p for p in PICTURES] + ['GRAF/LOGOH.SPR', 'GRAF/MENUH.SPR', 'GRAF/ATTRH.FNT',
            'GRAF/MENUH.FNT', 'MENU/MENU.COL', 'MENU/MENU.MLB', 'MAP1H/MAP1.COL', 'GEN/MENU.DTR']
            + ['MENU/%s.3DX' % name for name in MENU_OBJECTS] + ['LOCAL/' + name for name in TEXTS]
            + ['SOUND/MENU%d.RAW' % k for k in range(1, 10)] + ['MUSIC/MELODIC.BNK', 'MUSIC/DRUM.BNK'])
# The moving scenery uses the forward layout's models and sound references in either direction.
RACE_SOUND_TABLES = ('GEN/SFXSBASE.DTR', 'GEN/SPFXBASE.DTR', 'GEN/SPFXFULL.DTR') + tuple(
    f'MAP{i}/MAP{i}{suffix}' for i in range(1, 7) for suffix in ('DAT.DTR', 'ANM.SPL'))
MAT_TRANSPARENT, MAT_FLAT, MAT_REFLECTION, MAT_SEE_THROUGH = 64, 128, 160, 224
PATTERN_FLAT, PATTERN_ATLAS, PATTERN_ATLAS_ALPHA, PATTERN_REFLECTIVE = 0, 5, 6, 0x8000
UNITS_PER_METRE = 256.0
MAX_MEMBER = 64 * 1024 * 1024
# --letter-marks: a mark is an 8-connected part of a letter frame's glyph (its texels that differ from the space frame,
# the blank cube) of at most MARK_TEXELS texels inside a box of at most MARK_BOX (w, h); the blank cube's enlargement is
# taken MARK_MARGIN texels around it, blended over the outer texel.
MARK_TEXELS = 28
MARK_BOX = (7, 5)
MARK_MARGIN = 2
MARK_TOLERANCE = 16   # channel levels: smaller differences from the blank cube are the cube's own, not a glyph
MARK_EDGE = 2         # texels: parts touching a face's edge band (the cube's rim; the two faces meet at h / 2) are not marks
LETTER_MARK_METHODS = ('scale4x',)
# --race-screen: the race screen's big font and its start lights (GFX/GAME.DAT, extraction folder GAME).
RACE_SCREEN_METHODS = ('gameh',)
RACE_FONTS = {'GAMEH': (0,)}             # font 0: the end screen's texts and PLAY AGAIN?
RACE_SPRITES = {'GAMEH': (0, 1, 2, 3)}   # the start lights: off, one red, two red, green
RACE_REQUIRED = ['GAME/GAMEH.FNT', 'GAME/GAMEH.SPR']


class FormatError(ValueError):
    pass


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read_member(extract, name):
    path = Path(extract)/name
    if not path.is_file() or path.is_symlink():
        raise FormatError('Missing front-end member: ' + name)
    size = path.stat().st_size
    if not 0 < size <= MAX_MEMBER:
        raise FormatError('Empty or oversized front-end member: ' + name)
    return path.read_bytes()


# ---- Palettes and pictures ------------------------------------------------------------------

def vga_palette(data):
    """A 768-byte 6-bit VGA palette (.COL) -> 256 x 3 uint8 (0..255)."""
    if len(data) < 768:
        raise FormatError('Truncated palette')
    raw = np.frombuffer(data[:768], np.uint8).reshape(256, 3)
    if raw.max() > 63:
        raise FormatError('Not a 6-bit VGA palette')
    return ((raw.astype(np.uint16) * 255 + 31) // 63).astype(np.uint8)


def read_pcx(data):
    """An 8-bit single-plane RLE .PCX with its trailing 256-colour palette -> (indices HxW, palette)."""
    if len(data) < 128 + 769 or data[0] != 10 or data[2] != 1 or data[3] != 8 or data[65] != 1:
        raise FormatError('Unsupported PCX (8-bit, one plane, RLE expected)')
    x0, y0, x1, y1 = struct.unpack_from('<4H', data, 4)
    stride = struct.unpack_from('<H', data, 66)[0]
    w, h = x1 - x0 + 1, y1 - y0 + 1
    if not (0 < w <= 4096 and 0 < h <= 4096 and w <= stride <= 4096) or data[-769] != 12:
        raise FormatError('Invalid PCX extent or palette marker')
    need, end = stride * h, len(data) - 769
    out = bytearray()
    o = 128
    while len(out) < need:
        if o >= end:
            raise FormatError('Truncated PCX image data')
        c = data[o]
        o += 1
        if c >= 0xC0:
            if o >= end:
                raise FormatError('Truncated PCX run')
            out += bytes([data[o]]) * (c & 0x3F)
            o += 1
        else:
            out.append(c)
    idx = np.frombuffer(bytes(out[:need]), np.uint8).reshape(h, stride)[:, :w].copy()
    palette = np.frombuffer(data[-768:], np.uint8).reshape(256, 3).copy()
    return idx, palette


def palette_hex(palette):
    return bytes(palette.astype(np.uint8).ravel()).hex()


# ---- 2D elements ----------------------------------------------------------------------------

def bleed(rgb, known, iterations=GUTTER + 4):
    """Fills unknown texels with the average of their known neighbours, outward (no dark fringes)."""
    rgb = rgb.astype(np.float32)
    if known.all() or not known.any():
        return rgb
    for _ in range(iterations):
        acc = np.zeros_like(rgb)
        cnt = np.zeros(known.shape, np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx or dy:
                    k = np.roll(np.roll(known, dy, 0), dx, 1)
                    acc += np.roll(np.roll(rgb, dy, 0), dx, 1) * k[..., None]
                    cnt += k
        grow = (~known) & (cnt > 0)
        rgb[grow] = acc[grow] / cnt[grow][:, None]
        known = known | grow
        if known.all():
            break
    rgb[~known] = rgb[known].mean(axis=0)
    return rgb


def scale2x(img):
    """Scale2x (EPX) of an index/shade image: each texel becomes 2x2, corners take a neighbour's
    value where two edge neighbours agree, so diagonals stay sharp and no new values appear."""
    p = np.pad(img, 1, mode='edge')
    a, b, c, d, e = p[:-2, 1:-1], p[1:-1, :-2], p[1:-1, 2:], p[2:, 1:-1], img   # up, left, right, down
    out = np.empty((img.shape[0] * 2, img.shape[1] * 2), img.dtype)
    cond = (a != d) & (b != c)
    out[0::2, 0::2] = np.where(cond & (b == a), a, e)
    out[0::2, 1::2] = np.where(cond & (a == c), c, e)
    out[1::2, 0::2] = np.where(cond & (d == b), b, e)
    out[1::2, 1::2] = np.where(cond & (c == d), d, e)
    return out


def scale4x(img):
    return scale2x(scale2x(img))


def pack(sizes, width=SHEET_W):
    """Shelf packing, tallest first (ties by width, then input order) -> positions, height."""
    order = sorted(range(len(sizes)), key=lambda i: (-sizes[i][1], -sizes[i][0], i))
    pos = [None] * len(sizes)
    x = y = shelf = 0
    for i in order:
        w, h = sizes[i]
        if w > width:
            raise FormatError('Element wider than the atlas sheet')
        if x + w > width:
            x, y, shelf = 0, y + shelf, 0
        pos[i] = (x, y)
        x += w
        shelf = max(shelf, h)
    return pos, y + shelf


def collect_elements(extract, palettes, race_screen=False):
    """-> list of element dicts: sprites (RGBA in their screen palette) and glyphs (shades). race_screen: also the race
    screen's big font and start lights (GAMEH, --race-screen)."""
    items = []
    banks = [('GRAF', 'LOGOH', None), ('GRAF', 'MENUH', None)]
    if race_screen:
        banks += [('GAME', bank, kept) for bank, kept in RACE_SPRITES.items()]
    panel = 'GAME/CDFRONTH.PKC'
    stereo = race_screen and (Path(extract) / panel).is_file()
    if stereo:
        read_member(extract, panel)
        pixels, mask = scrspr.read_pkc(str(Path(extract) / panel))
        if not mask.any():
            raise FormatError('Empty stereo panel')
        rgba = scrspr.to_rgba(pixels, palettes['MAP1.COL'], mask)
        items.append(dict(kind='sprite', name='CDFRONTH.PKC', bank='CDFRONTH.PKC', index=0,
                          dx=0, dy=0, w=pixels.shape[1], h=pixels.shape[0], palette='MAP1.COL',
                          role='stereo_panel', rgba=rgba))
    for folder, bank, kept in banks:
        if stereo and bank == 'GAMEH':
            kept = kept + (7, 8, 9, 10, 57, 58, 61)
        path = Path(extract)/folder/(bank + '.SPR')
        read_member(extract, '%s/%s.SPR' % (folder, bank))
        try:
            sprites = scrspr.read_spr(str(path))
        except (struct.error, ValueError) as error:
            raise FormatError('Invalid sprite bank %s: %s' % (bank, error))
        if not 0 < len(sprites) <= 256 or (kept and len(sprites) <= max(kept)):
            raise FormatError('Unexpected sprite count in ' + bank)
        for k, s in enumerate(sprites):
            if kept is not None and k not in kept:
                continue
            if not (0 <= s['w'] <= 1024 and 0 <= s['h'] <= 1024):
                raise FormatError('Invalid sprite extent in %s/%d' % (bank, k))
            if s['w'] == 0 or s['h'] == 0:
                continue
            palette_name = SPRITE_PALETTES[bank](k)
            pal = palettes[palette_name]
            rgba = np.zeros(s['idx'].shape + (4,), np.uint8)
            rgba[..., :3] = pal[s['idx']]
            rgba[..., 3] = np.where(s['idx'] > 0, 255, 0)
            items.append(dict(kind='sprite', name='%s.SPR/%d' % (bank, k), bank=bank + '.SPR', index=k,
                              dx=int(s['dx']), dy=int(s['dy']), w=int(s['w']), h=int(s['h']),
                              palette=palette_name, role=SPRITE_ROLES[bank](k), rgba=rgba))
    fonts = []
    font_files = [('GRAF', name, None) for name in FONTS]
    if race_screen:
        font_files += [('GAME', name, kept) for name, kept in RACE_FONTS.items()]
    for folder, name, kept in font_files:
        read_member(extract, '%s/%s.FNT' % (folder, name))
        try:
            table = scrspr.read_fnt(str(Path(extract)/folder/(name + '.FNT')))
        except (struct.error, ValueError) as error:
            raise FormatError('Invalid font %s: %s' % (name, error))
        if kept and len(table) <= max(kept):
            raise FormatError('Font %s has too few faces' % name)
        for f, font in enumerate(table):
            if kept is not None and f not in kept:
                continue
            if not (0 < font['height'] <= 256 and 0 <= font['first'] <= 255 and 0 < len(font['chars']) <= 256
                    and font['first'] + len(font['chars']) <= 256):
                raise FormatError('Invalid font header in %s/%d' % (name, f))
            glyphs = []
            for k, shades in enumerate(font['chars']):
                if shades.max(initial=0) > 15:
                    raise FormatError('Invalid glyph shade')
                code = font['first'] + k
                glyph = dict(kind='glyph', name='%s.FNT/%d/%d' % (name, f, code), font='%s.FNT/%d' % (name, f),
                             code=code, w=int(shades.shape[1]), h=int(shades.shape[0]), shades=shades)
                if shades.shape[1] > 0 and shades.any():
                    items.append(glyph)
                glyphs.append(glyph)
            fonts.append(dict(name='%s.FNT/%d' % (name, f), file=name + '.FNT', index=f, height=int(font['height']),
                              first=int(font['first']), count=len(font['chars']), spacing=2, glyphs=glyphs))
    return items, fonts


def element_source(items):
    """The packed source sheet (original resolution): bled colour and coverage mask."""
    sizes = [(it['w'] + 2 * GUTTER, it['h'] + 2 * GUTTER) for it in items]
    pos, height = pack(sizes)
    height = max(4, (height + 3) & ~3)
    rgb = np.zeros((height, SHEET_W, 3), np.uint8)
    mask = np.zeros((height, SHEET_W), np.uint8)
    for it, (x, y) in zip(items, pos):
        w, h = it['w'], it['h']
        cell = np.zeros((h + 2 * GUTTER, w + 2 * GUTTER, 3), np.uint8)
        known = np.zeros(cell.shape[:2], bool)
        if it['kind'] == 'sprite':
            cell[GUTTER:GUTTER + h, GUTTER:GUTTER + w] = it['rgba'][..., :3]
            known[GUTTER:GUTTER + h, GUTTER:GUTTER + w] = it['rgba'][..., 3] > 0
        else:
            grey = (it['shades'].astype(np.uint16) * 17).astype(np.uint8)
            cell[GUTTER:GUTTER + h, GUTTER:GUTTER + w] = grey[..., None]
            known[GUTTER:GUTTER + h, GUTTER:GUTTER + w] = it['shades'] > 0
        rgb[y:y + h + 2 * GUTTER, x:x + w + 2 * GUTTER] = np.clip(bleed(cell, known) + 0.5, 0, 255).astype(np.uint8)
        mask[y:y + h + 2 * GUTTER, x:x + w + 2 * GUTTER] = np.where(known, 255, 0)
        it['sheet'] = (x, y)
    return rgb, mask


def crisp_alpha(up_mask):
    """Upscaled coverage -> a smooth but crisp alpha (steepened around its midpoint)."""
    m = up_mask.astype(np.float32) / 255.0
    a = np.clip((m - 0.5) / 0.35 + 0.5, 0.0, 1.0)
    return (a * a * (3.0 - 2.0 * a) * 255.0 + 0.5).astype(np.uint8)


# ---- Pictures -------------------------------------------------------------------------------

def side_extension(rgb, texels=EXTENSION):
    """Deterministic extension of a picture's left and right edges: the edge columns mirrored outward,
    blurred more and darkened more the farther they are from the picture (nothing is invented)."""
    h, w = rgb.shape[:2]
    reach = min(texels, w)
    blurs = []
    sigmas = (0.0, 1.5, 3.0, 6.0, 12.0, 24.0)
    for side in ('left', 'right'):
        band = rgb[:, :reach] if side == 'left' else rgb[:, w - reach:][:, ::-1]   # seam first
        band = np.concatenate([band, np.repeat(band[:, -1:], texels - reach, axis=1)], axis=1) if reach < texels else band
        levels = []
        for s in sigmas:
            img = Image.fromarray(np.ascontiguousarray(band))
            levels.append(np.asarray(img.filter(ImageFilter.GaussianBlur(s)) if s else img).astype(np.float32))
        d = (np.arange(texels, dtype=np.float32) + 0.5) / texels          # 0 at the seam, 1 outside
        pos = np.clip(np.sqrt(d) * (len(sigmas) - 1), 0, len(sigmas) - 1)
        lo = np.floor(pos).astype(int)
        hi = np.minimum(lo + 1, len(sigmas) - 1)
        f = (pos - lo)[None, :, None]
        stack = np.stack(levels)
        cols = np.arange(texels)
        out = stack[lo, :, cols].transpose(1, 0, 2) * (1 - f) + stack[hi, :, cols].transpose(1, 0, 2) * f
        out *= (1.0 - 0.55 * d ** 0.8)[None, :, None]
        out = np.clip(out + 0.5, 0, 255).astype(np.uint8)
        blurs.append(out[:, ::-1] if side == 'left' else out)              # left band: outer edge at x = 0
    return np.concatenate(blurs, axis=1)


# ---- Menu 3D objects ------------------------------------------------------------------------

class MenuMaterials:
    """MENU.MLB: 16-byte entries (type, record, max u, max v); record = (frames, colour, offsets...)."""

    def __init__(self, mlb, palette):
        self.mlb, self.palette = mlb, palette

    def entry(self, offset):
        if offset % 16 or offset + 16 > len(self.mlb):
            raise FormatError('Material offset outside MENU.MLB')
        mtype, rec, w, h = struct.unpack_from('<4i', self.mlb, offset)
        if mtype == MAT_FLAT or rec <= 0:
            return mtype, [], 0, 0
        if rec + 8 > len(self.mlb):
            raise FormatError('Material record outside MENU.MLB')
        frames = struct.unpack_from('<i', self.mlb, rec)[0]
        if not (1 <= frames <= 128 and rec + 8 + 4 * frames <= len(self.mlb) and 0 <= w < 256 and 0 <= h < 1024):
            raise FormatError('Invalid material record')
        bases = list(struct.unpack_from('<%di' % frames, self.mlb, rec + 8))
        for base in bases:
            if not 0 <= base or base + h * 256 + w >= len(self.mlb):
                raise FormatError('Material texels outside MENU.MLB')
        return mtype, bases, w, h

    def lookup(self, offset, colour, frame):
        """-> (pattern, rgba colour, texBase, texSize) of a face."""
        mtype, bases, w, h = self.entry(offset)
        flat = (PATTERN_FLAT, rgba32(self.palette, colour & 255), 0, 0)
        if not bases:
            return flat
        base = bases[frame] if frame < len(bases) else bases[0]
        pattern = PATTERN_ATLAS if mtype in (16, MAT_REFLECTION) else PATTERN_ATLAS_ALPHA
        if mtype == MAT_REFLECTION:
            pattern |= PATTERN_REFLECTIVE
        return pattern, rgba32(self.palette, colour & 255), base, (w & 0xFFFF) | ((h & 0xFFFF) << 16)


def rgba32(palette, index, alpha=255):
    r, g, b = (int(v) for v in palette[index])
    return r | (g << 8) | (b << 16) | (alpha << 24)


def variant_frame(name, variant, frames):
    if name == 'ALETTER':
        return variant if frames > 8 else 0
    if name.startswith('AAUTO'):
        return 4 * variant if frames >= 8 else 0
    return 0


def object_variants(name, meshes, materials):
    if name == 'ALETTER':
        return max(len(materials.entry(f.material)[1]) for m in meshes for f in m.faces)
    if name.startswith('AAUTO'):
        return 2 if any(len(materials.entry(f.material)[1]) >= 8 for m in meshes for f in m.faces) else 1
    return 1


def object_palette(name):
    """The screen palette an object is shown in: the letter cubes on every menu page (the pages agree on
    the cube texture's colours), the cars and their shadow on the car page, the maquettes on the track
    page. MENU.COL differs from the screens in the ramps the pictures use, so it is not used for them."""
    if name.startswith('AAUTO') or name == 'ASHADOW':
        return 'MENU4H.PCX'
    if name.startswith('AMAP'):
        return 'MENU3H.PCX'
    return 'MENU1H.PCX'


def export_menu_objects(extract, palettes, letter_frames=None):
    """-> (objects, parts, vertices (records of 12), indices, compact atlas RGBA, {(texBase, texSize): alpha}).
    The textures the objects use are repacked into a compact 256-wide atlas, each in its object's palette. A dict given
    as letter_frames receives the letter cube's character frames: {variant: (texBase, texSize)} in the compact atlas."""
    mlb = read_member(extract, 'MENU/MENU.MLB')
    objects, parts, vertices, indices = [], [], [], []
    keys = {}      # (MLB base, texSize, palette) -> texture id; vertices carry the id until the atlas is packed
    alpha_of = {}
    letter_textures = {}  # the letter cube's character frame per variant (texture id)
    for name in MENU_OBJECTS:
        palette_name = object_palette(name)
        materials = MenuMaterials(mlb, palettes[palette_name])
        data = read_member(extract, 'MENU/%s.3DX' % name)
        try:
            obj = scr3d.parse_object(data)
        except (scr3d.FormatError, struct.error, IndexError) as error:
            raise FormatError('Invalid menu object %s: %s' % (name, error))
        meshes = obj.lods[0] if obj.lods else []
        if not meshes:
            raise FormatError('Menu object without geometry: ' + name)
        variants = object_variants(name, meshes, materials)
        src_v = sum(len(m.vertices) for m in meshes)
        src_f = sum(len(m.faces) for m in meshes)
        first, triangles = len(parts), 0
        radius = 0.0
        for variant in range(variants):
            for m in meshes:
                start = len(indices)
                off = m.position
                for f in m.faces:
                    frames = len(materials.entry(f.material)[1])
                    frame = variant_frame(name, variant, frames)
                    pattern, colour, base, size = materials.lookup(f.material, f.colour, frame)
                    texture = 0
                    if pattern != PATTERN_FLAT:
                        texture = keys.setdefault((base, size, palette_name), len(keys))
                        alpha_of[texture] = alpha_of.get(texture, False) or (pattern & 0xFF) == PATTERN_ATLAS_ALPHA
                        if name == 'ALETTER' and frames > 8:
                            letter_textures[variant] = texture
                    n = np.array(f.normal, np.float64)
                    ln = float(np.linalg.norm(n))
                    normal = tuple(float(v) for v in (-n / ln if ln > 0 else (0.0, 1.0, 0.0)))
                    first_vertex = len(vertices)
                    for vi in f.indices:
                        q = m.vertices[vi]
                        pos = tuple((q[c] + off[c]) / UNITS_PER_METRE for c in range(3))
                        radius = max(radius, float(np.linalg.norm(pos)))
                        uv = (float(m.uvs[vi][0]), float(m.uvs[vi][1])) if m.uvs else (0.0, 0.0)
                        vertices.append([*pos, *normal, *uv, colour, pattern, texture, size])
                    for t in range(1, len(f.indices) - 1):
                        indices += [first_vertex, first_vertex + t, first_vertex + t + 1]
                        if variant == 0:
                            triangles += 1
                parts.append(dict(name=('%s_%s' % (name.lower(), m.name))[:31], object=len(objects), variant=variant,
                                  start=start, count=len(indices) - start,
                                  offset=tuple(c / UNITS_PER_METRE for c in off), flags=m.flags & 0xFFFFFFFF))
        expected = sum(len(f.indices) - 2 for m in meshes for f in m.faces)
        if triangles != expected:
            raise FormatError('Menu object %s lost faces (%d of %d triangles)' % (name, triangles, expected))
        objects.append(dict(name=name, first=first, count=len(parts) - first, variants=variants, source_vertices=src_v,
                            source_faces=src_f, triangles=triangles, radius=radius, palette=palette_name))
    # Compact atlas: shelf-packed rectangles in a 256-texel-wide atlas (address = base + v * 256 + u).
    order = sorted(keys, key=lambda k: keys[k])
    sizes = [((k[1] & 0xFFFF) + 1, (k[1] >> 16) + 1) for k in order]
    pos, height = pack(sizes, 256)
    atlas = np.zeros((max(1, height), 256, 4), np.uint8)
    source = np.frombuffer(mlb + b'\0' * 256, np.uint8)
    new_base = {}
    for (base, size, palette_name), (w, h), (x, y) in zip(order, sizes, pos):
        lut = np.zeros((256, 4), np.uint8)
        lut[:, :3] = palettes[palette_name]
        lut[:, 3] = 255
        lut[0, 3] = 0
        v, u = np.mgrid[0:h, 0:w]
        atlas[y:y + h, x:x + w] = lut[source[base + v * 256 + u]]
        new_base[keys[(base, size, palette_name)]] = y * 256 + x
    used = {}
    for vtx in vertices:
        if vtx[9] != PATTERN_FLAT:
            texture = vtx[10]
            vtx[10] = new_base[texture]
            used[(vtx[10], vtx[11])] = alpha_of[texture]
    if letter_frames is not None:
        sizes_of = {keys[k]: k[1] for k in keys}
        for variant, texture in letter_textures.items():
            letter_frames[variant] = (new_base[texture], sizes_of[texture])
    return objects, parts, [tuple(v) for v in vertices], indices, atlas, used


# ---- Letter marks ---------------------------------------------------------------------------

def letter_marks(frames):
    """The isolated small marks of the letter cube's character frames. frames: {variant: RGBA (h, w, 4)}, all of one
    size, variant 0 the space (the blank cube). -> (the blank cube, {variant: [(mask (h, w) bool of the mark, box (x0,
    y0, x1, y1) exclusive)]} for the frames that have any). The glyph of a frame is where it differs from the space
    frame by more than MARK_TOLERANCE in a channel (the frames' cube differs by a level here and there); parts that
    touch the rim of a face (MARK_EDGE) belong to the cube, not to a glyph."""
    background = frames[0] if 0 in frames else frames[sorted(frames)[0]]
    out = {}
    for v, img in frames.items():
        glyph = np.any(np.abs(img.astype(np.int16) - background.astype(np.int16)) > MARK_TOLERANCE, axis=2)
        seen = np.zeros_like(glyph)
        h, w = glyph.shape
        for y0 in range(h):
            for x0 in range(w):
                if not glyph[y0, x0] or seen[y0, x0]:
                    continue
                part, todo = [], [(y0, x0)]
                seen[y0, x0] = True
                while todo:
                    y, x = todo.pop()
                    part.append((y, x))
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            yy, xx = y + dy, x + dx
                            if 0 <= yy < h and 0 <= xx < w and glyph[yy, xx] and not seen[yy, xx]:
                                seen[yy, xx] = True
                                todo.append((yy, xx))
                ys, xs = zip(*part)
                box = (min(xs), min(ys), max(xs) + 1, max(ys) + 1)
                rim = (box[0] < MARK_EDGE or box[2] > w - MARK_EDGE or box[1] < MARK_EDGE or box[3] > h - MARK_EDGE or
                       (box[1] < h // 2 + MARK_EDGE and box[3] > h // 2 - MARK_EDGE))
                if not rim and len(part) <= MARK_TEXELS and box[2] - box[0] <= MARK_BOX[0] and box[3] - box[1] <= MARK_BOX[1]:
                    mask = np.zeros_like(glyph)
                    mask[list(ys), list(xs)] = True
                    out.setdefault(v, []).append((mask, box))
    return background, out


def compose_letter_marks(frames, tiles, gutter, background, marks):
    """Draws every mark as 'scale4x' of its own texels over the selected method's enlargement of the blank cube.
    tiles: {variant: HD tile RGB(A) with `gutter` HD texels round the frame}; changed in place. The blank cube around a
    mark comes from a frame whose texels there are the blank cube's (its own enlargement of nothing but the cube),
    blended into the frame's own enlargement over the margin's outer texel."""
    s = SCALE
    h, w = background.shape[:2]
    for v, items in marks.items():
        img, tile = frames[v], tiles[v]
        for mask, (x0, y0, x1, y1) in items:
            bx0, by0 = max(0, x0 - MARK_MARGIN), max(0, y0 - MARK_MARGIN)
            bx1, by1 = min(w, x1 + MARK_MARGIN), min(h, y1 + MARK_MARGIN)
            near = lambda d: np.all(np.abs(frames[d][by0:by1, bx0:bx1].astype(np.int16) -
                                           background[by0:by1, bx0:bx1].astype(np.int16)) <= MARK_TOLERANCE)
            donor = next((d for d in sorted(frames) if near(d)), v)
            hy0, hx0, hy1, hx1 = gutter + by0 * s, gutter + bx0 * s, gutter + by1 * s, gutter + bx1 * s
            own = tile[hy0:hy1, hx0:hx1].astype(np.float32)
            blank = tiles[donor][hy0:hy1, hx0:hx1].astype(np.float32)
            # weight of the blank cube: 1 inside, falling to 0 over the outermost source texel of the margin
            yy, xx = np.mgrid[0:hy1 - hy0, 0:hx1 - hx0]
            edge = np.minimum.reduce([yy + 0.5, xx + 0.5, (hy1 - hy0) - yy - 0.5, (hx1 - hx0) - xx - 0.5])
            wgt = np.clip(edge / s, 0.0, 1.0)[..., None]
            region = blank * wgt + own * (1.0 - wgt)
            # the mark's own texels (the blank cube elsewhere: one value) enlarged by scale4x
            src = img[by0:by1, bx0:bx1]
            packed = (src[..., 0].astype(np.uint32) | (src[..., 1].astype(np.uint32) << 8) |
                      (src[..., 2].astype(np.uint32) << 16) | (src[..., 3].astype(np.uint32) << 24))
            sentinel = np.uint32(0xFFFFFFFF) if not np.any(packed == 0xFFFFFFFF) else np.uint32(0)
            labels = np.where(mask[by0:by1, bx0:bx1], packed, sentinel)
            up = scale4x(labels)
            on = up != sentinel
            colours = np.stack([(up >> k) & 0xFF for k in (0, 8, 16, 24)], axis=-1).astype(np.float32)
            channels = region.shape[2]
            region[on] = colours[on][:, :channels]
            tile[hy0:hy1, hx0:hx1] = np.clip(region + 0.5, 0, 255).astype(tile.dtype)


def write_smnu(path, objects, parts, vertices, indices, atlas):
    with open(path, 'xb') as f:
        f.write(b'SMNU' + struct.pack('<7I', 1, len(objects), len(parts), len(vertices), len(indices),
                                      atlas.shape[1], atlas.shape[0]))
        for o in objects:
            f.write(o['name'].encode('ascii')[:31].ljust(32, b'\0') +
                    struct.pack('<6If I', o['first'], o['count'], o['variants'], o['source_vertices'],
                                o['source_faces'], o['triangles'], o['radius'], 0))
        for p in parts:
            f.write(p['name'].encode('ascii')[:31].ljust(32, b'\0') +
                    struct.pack('<4I3fI', p['object'], p['variant'], p['start'], p['count'], *p['offset'], p['flags']))
        for v in vertices:
            f.write(struct.pack('<8f4I', *v))
        f.write(np.asarray(indices, '<u4').tobytes())
        f.write(atlas.tobytes())


def cut(atlas, base, size):
    """The material's texels (the original addresses base + v * 256 + u)."""
    w, h = (size & 0xFFFF) + 1, (size >> 16) + 1
    flat = atlas.reshape(-1, 4)
    v, u = np.mgrid[0:h, 0:w]
    return flat[np.minimum(base + v * 256 + u, flat.shape[0] - 1)]


# ---- Upscaling ------------------------------------------------------------------------------

def bicubic(img):
    im = Image.fromarray(img)
    return np.asarray(im.resize((im.width * SCALE, im.height * SCALE), Image.BICUBIC))


class Upscaler:
    """Collects every network input and runs ONE inference (or the explicit CPU bicubic)."""

    def __init__(self, runner, root, model, cpu):
        self.runner, self.root, self.model, self.cpu = runner, root, model, cpu
        self.inputs = {}
        self.outputs = {}

    def add(self, name, img):
        if name in self.inputs:
            raise ValueError('Duplicate upscaler input')
        self.inputs[name] = np.ascontiguousarray(img)

    def run(self):
        if self.cpu:
            for name, img in self.inputs.items():
                self.outputs[name] = bicubic(img)
            return
        with tempfile.TemporaryDirectory(prefix='tse_s1fe_') as tmp:
            src, dst = Path(tmp)/'in', Path(tmp)/'out'
            src.mkdir()
            dst.mkdir()
            for name, img in self.inputs.items():
                Image.fromarray(img if img.ndim == 3 else np.repeat(img[..., None], 3, axis=2)).save(src/(name + '.png'))
            self.runner(self.root, self.model, str(src), str(dst))
            for name, img in self.inputs.items():
                with Image.open(dst/(name + '.png')) as out:
                    up = np.asarray(out.convert('RGB'))
                if up.shape[:2] != (img.shape[0] * SCALE, img.shape[1] * SCALE):
                    raise ValueError('Upscaled output has the wrong size: ' + name)
                self.outputs[name] = up if img.ndim == 3 else up[..., 0]


def menu_texture_sources(atlas, used):
    """Per material (texBase, texSize): the padded colour tile and coverage of the source sheet."""
    keys = sorted(used)
    PAD = 4
    tiles = []
    for key in keys:
        tex = cut(atlas, *key)
        alpha = used[key]
        known = tex[..., 3] > 0 if alpha else np.ones(tex.shape[:2], bool)
        rgb = bleed(tex[..., :3], known, 8) if alpha else tex[..., :3].astype(np.float32)
        rgb = np.pad(rgb, ((PAD, PAD), (PAD, PAD), (0, 0)), mode='wrap')
        cover = np.pad(np.where(known, 255, 0).astype(np.uint8), PAD, mode='wrap')
        tiles.append((key, np.clip(rgb + 0.5, 0, 255).astype(np.uint8), cover, alpha))
    sizes = [(t[1].shape[1], t[1].shape[0]) for t in tiles]
    pos, height = pack(sizes, 512)
    height = max(4, (height + 3) & ~3)
    sheet = np.zeros((height, 512, 3), np.uint8)
    mask = np.zeros((height, 512), np.uint8)
    for (key, rgb, cover, alpha), (x, y) in zip(tiles, pos):
        sheet[y:y + rgb.shape[0], x:x + rgb.shape[1]] = rgb
        mask[y:y + rgb.shape[0], x:x + rgb.shape[1]] = cover
    return [(key, alpha, x + PAD, y + PAD) for (key, _, _, alpha), (x, y) in zip(tiles, pos)], sheet, mask


def write_schd(stem, records, rgba):
    h, w = rgba.shape[:2]
    Image.fromarray(rgba, 'RGBA').save(str(stem) + '.png', compress_level=6)
    with open(str(stem) + '.bin', 'xb') as f:
        f.write(b'SCHD' + struct.pack('<5I', 2, SCALE, w, h, len(records)))
        for r in records:
            f.write(struct.pack('<7I', *r))


# ---- The pack -------------------------------------------------------------------------------

def generate(extract, out, *, runner=None, root=None, model=None, cpu=False, identity=None, letter_marks_method=None,
             race_screen_method=None):
    extract, out = Path(extract), Path(out)
    if out.exists():
        raise FileExistsError('The front-end output directory must be new')
    if race_screen_method is not None and race_screen_method not in RACE_SCREEN_METHODS:
        raise ValueError('Unknown race-screen method: ' + str(race_screen_method))
    for name in REQUIRED + (RACE_REQUIRED if race_screen_method else []):
        read_member(extract, name)
    if not cpu and runner is None:
        raise ValueError('Real-ESRGAN generation requires the guarded inference runner; no CPU fallback')
    if letter_marks_method is not None and letter_marks_method not in LETTER_MARK_METHODS:
        raise ValueError('Unknown letter-mark method: ' + str(letter_marks_method))
    out.mkdir()
    palettes = {'MENU.COL': vga_palette(read_member(extract, 'MENU/MENU.COL')),
                'MAP1.COL': vga_palette(read_member(extract, 'MAP1H/MAP1.COL'))}
    pictures = {}
    for name in PICTURES:
        idx, pal = read_pcx(read_member(extract, 'GRAF/%s.PCX' % name))
        if idx.shape != (400, 640):
            raise FormatError('Unexpected picture size: ' + name)
        palettes[name + '.PCX'] = pal
        pictures[name] = pal[idx]
    up = Upscaler(runner, root, model, cpu)

    # 2D atlas: sprites (network) and font shades (scale4x).
    items, fonts = collect_elements(extract, palettes, race_screen=race_screen_method is not None)
    sheet_rgb, sheet_mask = element_source(items)
    up.add('atlas_rgb', sheet_rgb)
    up.add('atlas_mask', sheet_mask)
    for name, rgb in pictures.items():
        up.add('pic_' + name, rgb)
    letter_frames = {}
    objects, parts, vertices, indices, menu_atlas, used = export_menu_objects(extract, palettes, letter_frames)
    tex_rects, tex_sheet, tex_mask = menu_texture_sources(menu_atlas, used)
    up.add('menu_rgb', tex_sheet)
    up.add('menu_mask', tex_mask)
    up.run()

    atlas = np.zeros((sheet_rgb.shape[0] * SCALE, SHEET_W * SCALE, 4), np.uint8)
    atlas[..., :3] = up.outputs['atlas_rgb']
    atlas[..., 3] = crisp_alpha(up.outputs['atlas_mask'])
    for it in items:   # font shades: exact pixel-art upscale, binary coverage
        if it['kind'] != 'glyph':
            continue
        x, y = it['sheet']
        x0, y0 = (x + GUTTER) * SCALE, (y + GUTTER) * SCALE
        sh = scale4x(it['shades'])
        g0 = GUTTER * SCALE
        atlas[y0 - g0:y0 + sh.shape[0] + g0, x0 - g0:x0 + sh.shape[1] + g0] = 0
        grey = (sh.astype(np.uint16) * 17).astype(np.uint8)
        cell = np.zeros((sh.shape[0] + 2 * g0, sh.shape[1] + 2 * g0, 3), np.uint8)
        known = np.zeros(cell.shape[:2], bool)
        cell[g0:-g0, g0:-g0] = grey[..., None]
        known[g0:-g0, g0:-g0] = sh > 0
        atlas[y0 - g0:y0 + sh.shape[0] + g0, x0 - g0:x0 + sh.shape[1] + g0, :3] = \
            np.clip(bleed(cell, known, g0 + 2) + 0.5, 0, 255).astype(np.uint8)
        atlas[y0:y0 + sh.shape[0], x0:x0 + sh.shape[1], 3] = np.where(sh > 0, 255, 0)
    Image.fromarray(atlas, 'RGBA').save(out/'S1FE_atlas.png', compress_level=6)

    def rect(it):
        x, y = it['sheet']
        return [(x + GUTTER) * SCALE, (y + GUTTER) * SCALE, it['w'] * SCALE, it['h'] * SCALE]

    sprites = [dict(name=it['name'], bank=it['bank'], index=it['index'], role=it['role'], dx=it['dx'], dy=it['dy'],
                    w=it['w'], h=it['h'], palette=it['palette'], rect=rect(it)) for it in items if it['kind'] == 'sprite']
    font_records = []
    for font in fonts:
        glyphs = []
        for g in font['glyphs']:
            glyphs.append([g['code'], g['w'], *(rect(g) if 'sheet' in g else [0, 0, 0, 0])])
        font_records.append(dict(name=font['name'], file=font['file'], index=font['index'], height=font['height'],
                                 first=font['first'], count=font['count'], spacing=font['spacing'], glyphs=glyphs))

    picture_records = []
    for name, rgb in pictures.items():
        hd = up.outputs['pic_' + name]
        Image.fromarray(hd, 'RGB').save(out/('S1FE_pic_%s.png' % name), compress_level=6)
        Image.fromarray(side_extension(rgb), 'RGB').save(out/('S1FE_pic_%s_ext.png' % name), compress_level=6)
        picture_records.append(dict(name=name + '.PCX', palette=name + '.PCX', width=640, height=400,
                                    file='S1FE_pic_%s.png' % name, hd_width=hd.shape[1], hd_height=hd.shape[0],
                                    extension=dict(file='S1FE_pic_%s_ext.png' % name, texels=EXTENSION,
                                                   max_aspect=EXTENSION_ASPECT)))

    # Menu objects and their HD textures.
    write_smnu(out/'S1FE_menu.smnu', objects, parts, vertices, indices, menu_atlas)
    up_rgb, up_mask = up.outputs['menu_rgb'], up.outputs['menu_mask']
    records = []
    hd_tiles = []
    for key, alpha, x, y in tex_rects:
        w, h = ((key[1] & 0xFFFF) + 1) * SCALE, ((key[1] >> 16) + 1) * SCALE
        g = GUTTER * SCALE // 2
        tile = np.zeros((h + 2 * g, w + 2 * g, 4), np.uint8)
        tile[..., :3] = up_rgb[y * SCALE - g:y * SCALE + h + g, x * SCALE - g:x * SCALE + w + g]
        tile[..., 3] = (crisp_alpha(up_mask[y * SCALE - g:y * SCALE + h + g, x * SCALE - g:x * SCALE + w + g])
                        if alpha else 255)
        hd_tiles.append((key, alpha, tile, g))
    if letter_marks_method == 'scale4x' and letter_frames:
        # The letter cube's isolated small marks: scale4x of their own texels over the blank cube's enlargement.
        frames = {v: cut(menu_atlas, *k) for v, k in letter_frames.items()}
        tiles = {v: next(t[2] for t in hd_tiles if t[0] == k) for v, k in letter_frames.items()}
        background, marks = letter_marks(frames)
        compose_letter_marks(frames, tiles, GUTTER * SCALE // 2, background, marks)
    sizes = [(t[2].shape[1], t[2].shape[0]) for t in hd_tiles]
    pos, height = pack(sizes, 2048)
    hd_atlas = np.zeros((max(4, (height + 3) & ~3), 2048, 4), np.uint8)
    for (key, alpha, tile, g), (x, y) in zip(hd_tiles, pos):
        hd_atlas[y:y + tile.shape[0], x:x + tile.shape[1]] = tile
        info = 12 | (0x100 if alpha else 0x200)   # class 12 (car/object parts), alpha meaning
        records.append((key[0], key[1], x + g, y + g, tile.shape[1] - 2 * g, tile.shape[0] - 2 * g, info))
    write_schd(out/'S1FE_menu_hd', records, hd_atlas)

    # Texts, menu tables, sounds and music: extracted members, read at run time by later increments.
    copies = {'texts': [('LOCAL/' + n, 'text/' + n) for n in TEXTS], 'tables': [('GEN/MENU.DTR', 'tables/MENU.DTR')],
              'sounds': [('SOUND/' + p.name, 'sound/' + p.name) for p in sorted((extract/'SOUND').iterdir())
                         if p.is_file() and p.suffix.upper() == '.RAW'],
              'music': [('MUSIC/' + p.name, 'music/' + p.name) for p in sorted((extract/'MUSIC').iterdir())
                        if p.is_file() and p.suffix.upper() in ('.HMP', '.BNK')]}
    # A standalone front-end extraction can lack race data. Never invent a
    # sample or map an object by name in place of its original row index.
    for source in RACE_SOUND_TABLES:
        if (extract/source).is_file():
            copies['tables'].append((source, 'tables/' + Path(source).name))
    members = {}
    for group, pairs in copies.items():
        members[group] = []
        for source, target in pairs:
            data = read_member(extract, source)
            (out/target).parent.mkdir(exist_ok=True)
            with open(out/target, 'xb') as f:
                f.write(data)
            row = dict(name=Path(source).name, file=target, source=source)
            if group == 'sounds':
                row['format'] = 'raw-pcm-8bit-mono-11025'   # per the inventory; checked by the audio increment
            members[group].append(row)

    methods = {'sprites': 'cpu-bicubic-x4' if cpu else 'realesrgan-x4',
               'fonts': 'scale4x-shades',
               'pictures': 'cpu-bicubic-x4' if cpu else 'realesrgan-x4',
               'picture_extensions': 'mirror-blur-darken-x1',
               'menu_textures': 'cpu-bicubic-x4' if cpu else 'realesrgan-x4'}
    if letter_marks_method:
        methods['menu_letter_marks'] = letter_marks_method
    if race_screen_method:
        methods['race_screen'] = race_screen_method
    manifest = dict(format=FORMAT, version=VERSION, scale=SCALE,
                    layout=dict(width=640, height=400, display_aspect=[4, 3], low_set=[320, 200]),
                    methods=methods, upscaler=identity,
                    palettes=[dict(name=k, rgb=palette_hex(v)) for k, v in palettes.items()],
                    atlas=dict(file='S1FE_atlas.png', width=atlas.shape[1], height=atlas.shape[0]),
                    sprites=sprites, fonts=font_records, pictures=picture_records,
                    menu_objects=dict(file='S1FE_menu.smnu', hd='S1FE_menu_hd.bin', hd_image='S1FE_menu_hd.png',
                                      hd_materials=len(records), letter_first_code=32,
                                      objects=[dict(name=o['name'], palette=o['palette'], variants=o['variants'],
                                                    parts=o['count'],
                                                    source_vertices=o['source_vertices'], source_faces=o['source_faces'],
                                                    triangles=o['triangles'], radius=round(o['radius'], 4))
                                               for o in objects]),
                    **members)
    files = sorted(p for p in out.rglob('*') if p.is_file())
    manifest['files'] = [dict(path=p.relative_to(out).as_posix(), size=p.stat().st_size, sha256=digest(p)) for p in files]
    with open(out/MANIFEST, 'x', encoding='utf-8') as f:
        json.dump(manifest, f, sort_keys=True, indent=1)
        f.write('\n')
    return manifest


def validate_pack(directory):
    """Checks a generated pack against its manifest (format, files and hashes, element rectangles inside
    the atlas, menu object counts). Returns the manifest."""
    directory = Path(directory)
    manifest = json.loads((directory/MANIFEST).read_text(encoding='utf-8'))
    if manifest.get('format') != FORMAT or manifest.get('version') != VERSION:
        raise FormatError('Unsupported front-end pack')
    listed = set()
    for row in manifest['files']:
        path = directory/row['path']
        if (not path.is_file() or path.stat().st_size != row['size'] or digest(path) != row['sha256']
                or Path(row['path']).is_absolute() or '..' in Path(row['path']).parts):
            raise FormatError('Front-end pack file missing or changed: ' + row['path'])
        listed.add(row['path'])
    actual = {p.relative_to(directory).as_posix() for p in directory.rglob('*') if p.is_file()} - {MANIFEST}
    if actual != listed:
        raise FormatError('Front-end pack has unlisted or missing files')
    with Image.open(directory/manifest['atlas']['file']) as im:
        aw, ah = im.size
    if (aw, ah) != (manifest['atlas']['width'], manifest['atlas']['height']):
        raise FormatError('Atlas size differs from the manifest')
    rects = [s['rect'] for s in manifest['sprites']] + [g[2:] for f in manifest['fonts'] for g in f['glyphs'] if g[4]]
    for x, y, w, h in rects:
        if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > aw or y + h > ah:
            raise FormatError('Atlas rectangle outside the atlas')
    with open(directory/manifest['menu_objects']['file'], 'rb') as f:
        head = f.read(32)
    if head[:4] != b'SMNU' or struct.unpack_from('<I', head, 4)[0] != 1:
        raise FormatError('Unsupported menu object file')
    if [o['name'] for o in manifest['menu_objects']['objects']] != MENU_OBJECTS:
        raise FormatError('Menu objects incomplete')
    return manifest


# ---- CPU previews (evidence; nothing here is part of the pack) --------------------------------

def preview(pack_dir, out_dir):
    """Writes CPU previews: the atlas on a checker, every font through a few palette ramps, and every
    picture with its extension at 16:9, 16:10 and 21:9 (picture at 4:3 inside, extension around)."""
    pack_dir, out_dir = Path(pack_dir), Path(out_dir)
    out_dir.mkdir(exist_ok=False)
    manifest = validate_pack(pack_dir)
    atlas = np.asarray(Image.open(pack_dir/manifest['atlas']['file']).convert('RGBA')).astype(np.float32)
    yy, xx = np.mgrid[0:atlas.shape[0], 0:atlas.shape[1]]
    checker = np.where(((yy // 32) + (xx // 32)) % 2 == 0, 70.0, 100.0)[..., None]
    a = atlas[..., 3:4] / 255.0
    Image.fromarray((atlas[..., :3] * a + checker * (1 - a)).astype(np.uint8)).save(out_dir/'atlas_on_checker.png')
    palettes = {p['name']: np.frombuffer(bytes.fromhex(p['rgb']), np.uint8).reshape(256, 3) for p in manifest['palettes']}
    for font in manifest['fonts']:
        lines = []
        for palette, colour in (('MENU4H.PCX', 2), ('MENU4H.PCX', 15), ('MENU1H.PCX', 3), ('MAP1.COL', 2)):
            ramp = palettes[palette][colour * 16:colour * 16 + 16].astype(np.float32)
            row = []
            for code, width, x, y, w, h in font['glyphs'][33:59] or font['glyphs']:
                if not w:
                    continue
                g = atlas[y:y + h, x:x + w]
                s = g[..., 0] / 255.0 * 15.0
                lo = np.clip(np.floor(s).astype(int), 0, 15)
                hi = np.clip(lo + 1, 0, 15)
                f = (s - lo)[..., None]
                rgb = ramp[lo] * (1 - f) + ramp[hi] * f
                cell = np.full((font['height'] * SCALE, w + 8, 3), 40.0)
                al = g[..., 3:4] / 255.0
                cell[:h, :w] = rgb * al + cell[:h, :w] * (1 - al)
                row.append(cell)
            lines.append(np.concatenate(row, axis=1))
        width = max(l.shape[1] for l in lines)
        sheet = np.concatenate([np.pad(l, ((4, 4), (0, width - l.shape[1]), (0, 0)), constant_values=40) for l in lines])
        Image.fromarray(sheet.astype(np.uint8)).save(out_dir/('font_%s.png' % font['name'].replace('/', '_').replace('.', '_')))
    for pic in manifest['pictures']:
        core = Image.open(pack_dir/pic['file']).convert('RGB')
        ext = np.asarray(Image.open(pack_dir/pic['extension']['file']).convert('RGB'))
        n = pic['extension']['texels']
        H = 720
        core_w = int(round(H * 4 / 3))
        for label, aspect in (('16x9', 16 / 9), ('16x10', 16 / 10), ('21x9', 21 / 9)):
            W = int(round(H * aspect))
            canvas = np.zeros((H, W, 3), np.uint8)
            x0 = (W - core_w) // 2
            side = x0
            band_w = int(round(n * core_w / 640))      # extension texels in display pixels
            left = np.asarray(Image.fromarray(ext[:, :n]).resize((band_w, H), Image.BILINEAR))
            right = np.asarray(Image.fromarray(ext[:, n:]).resize((band_w, H), Image.BILINEAR))
            if side > 0:
                canvas[:, :x0] = left[:, band_w - side:] if side <= band_w else np.pad(
                    left, ((0, 0), (side - band_w, 0), (0, 0)), mode='edge')
                canvas[:, x0 + core_w:] = right[:, :W - x0 - core_w] if W - x0 - core_w <= band_w else np.pad(
                    right, ((0, 0), (0, W - x0 - core_w - band_w), (0, 0)), mode='edge')
            canvas[:, x0:x0 + core_w] = np.asarray(core.resize((core_w, H), Image.LANCZOS))
            Image.fromarray(canvas).save(out_dir/('picture_%s_%s.png' % (pic['name'][:-4], label)))
    return manifest


def main(*, upscale_runner=None, upscaler_identity=None):
    args = sys.argv[1:]
    if args[:1] == ['preview'] and len(args) == 3:
        preview(args[1], args[2])
        return 0

    def option(name):
        return args[args.index(name) + 1] if name in args else None

    extract, out = option('--extract'), option('--out')
    cpu = '--cpu-upscale' in args
    marks = option('--letter-marks')
    if marks is not None and marks not in LETTER_MARK_METHODS:
        raise SystemExit('--letter-marks: expected one of ' + ', '.join(LETTER_MARK_METHODS))
    race = option('--race-screen')
    if race is not None and race not in RACE_SCREEN_METHODS:
        raise SystemExit('--race-screen: expected one of ' + ', '.join(RACE_SCREEN_METHODS))
    if not extract or not out:
        raise SystemExit(__doc__)
    if cpu and ('--upscayl' in args or '--model' in args or upscale_runner is not None):
        raise SystemExit('--cpu-upscale cannot be combined with a network model or runner')
    if not cpu and upscale_runner is None:
        raise SystemExit('The default Real-ESRGAN method runs only through the guarded local generation worker; '
                         'select --cpu-upscale explicitly for the CPU alternative')
    manifest = generate(extract, out, runner=upscale_runner, root=option('--upscayl'), model=option('--model'),
                        cpu=cpu, identity=upscaler_identity, letter_marks_method=marks, race_screen_method=race)
    print('S1 front-end pack: %d sprites, %d fonts, %d pictures, %d menu objects, %d files' % (
        len(manifest['sprites']), len(manifest['fonts']), len(manifest['pictures']),
        len(manifest['menu_objects']['objects']), len(manifest['files'])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
