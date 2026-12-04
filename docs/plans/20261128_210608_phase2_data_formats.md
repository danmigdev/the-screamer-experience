# Phase 2 - Screamer data formats (reverse engineering)

Created: 2026-11-28 21:06
Status: in progress - original tracks render in the new engine (demo working)
Parent plan: `20261128_203634_screamer_port_renderer.md`

## Goal

Decode the original Screamer data well enough to show a real track in the new renderer:
decompression, palettes, textures, track geometry. Every format decision is checked
against the game executable (`game/Screamer/SCREAMER/STARTH.EXE`), not guessed.

## Tooling (set up 2026-11-28)

- `tools/.venv`: Python 3.12 venv with capstone 5.0.7 (disassembly), unicorn 2.1.4
  (x86 emulation of the game's own routines for ground truth), numpy, pillow.
- `tools/le.py`: loader for the LE (DOS/4GW linear executable) format: object table,
  page map, fixups applied, produces a flat 32-bit image with linear addresses.
- Analysis scripts under `tools/`, run from the project root:
  `tools\.venv\Scripts\python tools\<script>.py ...`
- The game data and executable are treated as data only: never executed natively.

## Steps

1. [x] LE loader + flat image + disassembly (`tools/le.py`, `tools/disasm.py`,
       `tools/strings_xref.py`).
2. [x] Located file names and the archive / object loaders in the executable.
3. [x] LZW decoder reimplemented (`tools/lzw.py`) and verified byte for byte against the
       game's own routine run under Unicorn (`tools/emu_lzw.py`), up to 2.6 MB members.
4. [x] All archives extracted (`tools/scrdat.py extract-all game\... work\extract`).
5. [x] Palettes, texture atlas, sky panorama decoded.
6. [x] Track geometry + layout decoded; all 6 tracks export (`tools/export_track.py`).
7. [x] C++ loader (`src/ScreamerScene.*`) and renderer support (atlas, panorama sky,
       alpha test); demo: `demo.bat [MAP1..MAP6]`.
8. [ ] Back-face culling as in the original (some banners show mirrored from behind).
9. [ ] Decode `.SPL` splines (opponent / camera / animation paths), use the real racing
       line instead of the chained road-piece centres.
10. [ ] MMP lists 2-4 (different record sizes: likely road surface / collision data).
11. [ ] Material types (0/16/64/128/160/224), animated textures (multi-frame records),
       car colour variants (`CARS_DATA` animation `x8000`), face flags.
12. [ ] Car LODs/frames (AUTO*.3DX has 12 frames), shading table `.SMG`, `.MRK`, `.PKC`.

## Findings (all verified against STARTH.EXE unless marked otherwise)

### Archives (`*.DAT`, sub_04C128)
- Last u32 = directory size; directory precedes it; 32-byte entries:
  `name[16] XOR 0x3A, u32 offset, u32 packed, u32 size, u32 flags` (bit0 text, bit1 LZW).
- `REPLAYS/DUMMY.DAT` is not an archive.

### LZW (sub_04D360 / 04D3FC / 04D4C4 / 04D844)
- LSB-first variable-width codes, 9..12 bits, clear 256, end 257, first free 258,
  width grows when next code reaches 2^width, KwKwK handled, 1 KB input buffering.

### Text records (`*.DTR`, sub_015460)
- Named lists `NAME ... END_LIST`, `*` comment lines, tokens typed by prefix:
  `d` int, `f` float, `x` hex, `s` string (12 bytes). E.g. `TRACK_DATA`, `OPPONENTS`,
  `CARS_DATA`, `OSTACLES`, `ANIMATIONS`, `SOUND_FX`.

### 3D objects (`*.3DX`, `.UNR` entries; format inferred from data, parser strict)
- Object: radius, frame count, 3 LOD tables of 65 mesh offsets (0x018/0x11C/0x220).
- Mesh: counts, vertex/UV offsets, 16 painter's-algorithm face orders, name, faces.
- Vertex int16 xyz (+Y up), UV u16 x3 per vertex normalised to 0..255,
  face 36 bytes: material (byte offset into the .MLB table), 3-4 vertex offsets, plane.
- Validated on 137 models and all 6 tracks without errors.

### Track (`MAPn.UNR` + `MAPn.MMP`, sub_04C98C / sub_04CB4C)
- UNR: `u32 size, u32 count, u32 offsets[count]`, then object data; objects are a
  library of pieces in local coordinates.
- MMP: 256x256 sparse grid (two levels of 256 offsets, -1 empty); cell = 5 list
  pointers + 5 counts; lists 0 (road) and 1 (scenery) hold 64-byte instances
  `(object, flag, x, y, z, 0, angle, 0, -1, ...)`.
- Yaw: 2048 units per turn, negative sign (best vertex coincidence between adjacent
  pieces on MAP1 and MAP3 among 16 tested conventions; top-down plot is a closed circuit).
- Scale: ~256 units per metre (MAP1 racing line 2.4 km).

### Materials and textures (`MAPn.MLB`, `MAPn.COL`, `MAPn.BCK`; inferred from data)
- `.MLB`: 16-byte entries `(type, record offset, max u, max v)`; record =
  `(frames, flat colour index, texel offsets...)`; texels are a linear 8-bit atlas with a
  256-texel stride: `texel(u,v) = mlb[offset + v*256 + u]`, `u = uvNorm * (maxU+1) / 256`.
- Palette index 0 is transparent (tree billboards, fences).
- `.COL` 6-bit VGA palette; `.BCK` 512x256 PCX sky panorama with skyline.

## Demo (2026-11-28)

`demo.bat MAP1` (or MAP2..MAP6): original geometry, textures, sky panorama and car model,
D3D12 with DLAA by default (F1 cycles DLSS modes). Screenshots in `docs/screenshots/`.
Generated data (`work/`) is derived from the game files and must not be redistributed.

## Update 2026-11-28 (evening)

- Back-face culling: stored face normals point inward (away from the visible side) and the
  vertex order is consistently clockwise-front in our LH space (30,741 of 30,754 track faces);
  hardware culling enabled for original content. Car models face -Z (side profile: nose at
  -Z, rear wing at +Z), verified with an offline painter's render.
- `.SPL` decoded: several splines per file (`count, start_node, count x 56`), points are a
  linked list (`+0x10` = next). Opponent lines (10 per track) exported with road heights;
  97-100% of samples on a road surface on all six tracks.
- Ten cars start from the grid on their own racing line; video capture via ffmpeg
  (`--record`), first clip in `docs/videos/`.
- Stutter: windowed presentation is paced by the compositor clock of the primary monitor
  (60.57 Hz, AMD iGPU) while the RTX monitor runs at 60.00 Hz: one dropped frame every
  ~1.75 s. Borderless fullscreen on the RTX monitor: median 16.67 ms, p99 16.8 ms, no
  hitches after start-up. `demo.bat` now uses `--fullscreen`.

## Existing project: ItsDanik/openscreamer (found 2026-11-28)

A complete reimplementation of Screamer and Screamer 2 in C/SDL2 (GPL-3.0, started
2026-10-11), with software 8-bit rendering, full game logic, menus, sound and FM music, and
detailed format notes (`CLAUDE.md`, `docs/NOTES.md`). Its notes confirm our findings
(archive, LZW, 3DX layout, MMP grid, 2048 units per turn, linked splines) and add:
- `.SPL`: the curve is a quadratic B-spline over the handles, two pieces per node; the header
  field is the start node (start nodes = starting grid).
- `.MLB` material types: 16 solid, 64 colour 0 transparent, 224 see-through via SMG,
  128 flat colour from the face (+0x02), 160 reflection. (Our exporter alpha-tests index 0
  for every type: to be restricted to type 64.)
- MMP array 2 = road centre points, array 3 = wall segments; `.MRK` = lap markers.
The name "OpenScreamer" is therefore already in use. User decisions (2026-11-28): project
renamed **OpenScreamer RTX** (exe `OpenScreamerRTX.exe`); fork-vs-independent decided later.

Applied right after (verified on all six tracks):
- Object blocks are PARTS, not animation frames: each has a position record (`+0x0C` ->
  i32 xyz at +16). Cars = body centre / front / rear + 4 tyres + 4 hub discs + lights;
  rendering only block 0 had left holes in the bodies and no wheels. Left parts sit at +X,
  consistent with the car facing -Z.
- Splines: exact quadratic B-spline over the handles from the start node (grid). 98.6-100%
  of samples on a road surface.
- Materials by type: 64 alpha-tested, 128 flat face colour (+0x02), others opaque
  (224 translucency and 160 reflection still drawn as plain textures).
- New clip: `docs/videos/openscreamer_rtx_map1_cars.mp4`.

Known gaps: no collisions (cars overlap, an opponent can clip the camera), wheels do not
spin or steer, no translucency (224) or reflections (160).

## Progress log

- 2026-11-28 21:06: plan created, tooling installed.
- 2026-11-28: archive format, LZW (emulator-verified), text records, 3D object format,
  track layout, textures and sky decoded; all six tracks export; demo running in the
  engine with DLAA / DLSS. Fixed along the way: UV normalisation, car facing -Z,
  BGR sky colours (C++ argument evaluation order), index-0 transparency.
