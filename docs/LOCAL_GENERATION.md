# Safe local S1 generation

## Product contract

Users launch `tse.exe` or an installed shortcut. This code is the internal conversion worker behind the installation flow, not a replacement batch/Python product launcher. Managed dependency provisioning and a native graphical setup/progress interface remain separate work; developer commands below are not the finished end-user installation procedure.

The default versioned recipe is **`s1-map1-shadow-realesrgan-v11`**, for one supported reference set of Screamer 1995 MAP1/Shadow inputs and the original S1 front end. [Real-ESRGAN](REALESRGAN.md) is the owner-selected default; missing resources or failed inference stop generation rather than selecting bicubic. CPU v12 is explicit opt-in; earlier Real-ESRGAN (v1-v10) and CPU (v1-v11) recipe files remain unchanged historical evidence and are no longer selectable. v5/v6 (CPU) added the classic S1 driving data (`MAP1_drive.json`); v6/v7 (CPU) added the original front end's assets (`frontend/`, S1-072 increment 0, below); v7/v8 (CPU) added MAP1's original camera posts (`MAP1_cameras.json`, S1-072 increment 2, below); v8/v9 (CPU) name the letter cube's marks method explicitly (`frontend_methods.menu_letter_marks = scale4x`, S1-072 increment 3b, below), which changes only the menu objects' HD image and the pack manifest, and write the driving data's version 4: the opponents of each difficulty file (`opponents`: the mean max_spd and accel of each MAP1A..E.DTR's OPPONENTS rows, for the S1 races' DIFFICULTY); v9/v10 (CPU) add the race screen's art to the front-end pack (`frontend_methods.race_screen = gameh`, S1-072 increment 5a, below), which changes only the 2D atlas and the pack manifest; v10/v11 (CPU) add the race screen's HUD art (`GAME_hud.png`, `.bin`, `.json` next to the track, S1-072 increment 5b, below) as a stage after the others; v11/v12 (CPU) differ from v10/v11 (CPU) only by the pinned source hash of `tools/s1_generate.py`, whose process affinity now fits machines with 4 or fewer logical cores (below), and every generated file is byte-identical to theirs. The MAP1 HD/geometry payload, the rest of the driving data, the camera posts and every other front-end file are unchanged. Recipes generate from original archives, not a previously repaired SCRM or cached HD pack. World, Screamer 2 and Rally remain frozen.

## Safe DAT boundary

Use `tools/safe_scrdat.py` or the `scrdat.py` CLI/extract API for untrusted extraction. Legacy `scrdat.read_directory` / `member_data` are low-level forensic APIs retained for existing callers, not the new security boundary. Frozen-game wrappers are not silently rewritten or certified by this task.

The boundary:

- Allows only flat, bounded ASCII DOS-style names; rejects traversal, separators, drive/stream names, reserved devices, trailing-dot/space aliases, duplicate/case-aliased names and unterminated names.
- Validates archive/footer/directory sizes, member ranges, nonoverlap, known flags, nonempty declared sizes and plain/compressed lengths before publication.
- Bounds archives to 128 MiB, individual decoded members to 64 MiB, total decoded output to 512 MiB and members to 8,192. Archive-set extraction additionally caps archive count at 64 and enforces aggregate member/decoded-byte limits.
- Rejects reparse/symlink input/output paths. Existing output directories, including empty ones, are never adopted or merged.
- Writes into a unique private staging directory with exclusive file creation, then publishes using atomic no-replace directory rename. Concurrent output creation does not get overwritten.
- Retains failed staging and a diagnostic record; failure does not publish a completed target. `extract-all` fails rather than silently skipping corrupt archives or merging equal basenames.
- Preserves the game's output-limited LZW contract while strict extraction rejects a dictionary entry that would exceed the declared output size. Truncated members cannot borrow bytes from adjacent payloads.

Limits defend this extraction operation, not arbitrary future decoders or hostile processes already able to rewrite the user's filesystem. Do not execute anything from original media or run an interpreter from an extracted/download directory.

## Fixed original-input recipe

`tools/recipes/s1_map1_realesrgan_v11.json` contains the default archive SHA256/size identities, dependency versions, trusted tool-source hashes, the exact upscaler/model/settings lock and the explicit per-asset front-end methods (`frontend_methods`). `s1_map1_cpu_v12.json` is the explicit CPU alternative; older recipe files are not rewritten to match new source. These revisions pin the integrated metadata/terrain tooling, `tools/s1_drive_data.py`, `tools/s1_frontend.py`, `tools/scrspr.py`, `tools/s1_cameras.py` and `tools/hud_assets.py`, but explicitly pass `--no-surfaces`, `--no-terrain-blend`, `--no-waterfalls` and `--no-anim`: ambient decoded physics tables and other games' archives remain outside the nine-archive S1 input contract, and accepted geometry is unchanged until separate terrain-content acceptance. The currently supported paths under the user-selected Screamer installation are:

```text
DATA/MAP1.DAT    track data (MAP1.MRK markers, MAP1OPP.SPL racing lines, MAP1A..E.DTR track data, MAP1CAM/RPL.SPL camera posts)
GFX/MAP1H.DAT    geometry, layout (UNR, MMP) and car models (AUTOnn.3DX)
GFX/GAME.DAT     cockpit
DATA/GEN.DAT     car records (CARS.DTR), added in v5/v6 for the classic driving data; menu tables (MENU.DTR)
GFX/GRAF.DAT     front end (v6/v7): pictures (MENU1-4H, LOAD1-6H, CHAMP0-7H, NETH .PCX), logos and menu sprites (LOGOH/MENUH.SPR), fonts (ATTRH/MENUH.FNT)
GFX/MENU.DAT     front end (v6/v7): the menu 3D objects (ALETTER, AAUTO00-06, ASHADOW, AMAP1-6 .3DX), MENU.MLB, MENU.COL
DATA/LOCAL.DAT   front end (v6/v7): the texts (ATTR, CARDAT, CHAMP, GAME, MENU, SCORE, TRACKDAT .TXT)
DATA/SOUND.DAT   front end (v6/v7): the sound samples (.RAW), extracted for the later audio increments
DATA/MUSIC.DAT   front end (v6/v7): the FM music (MUSIC1-7.HMP, MELODIC/DRUM.BNK), extracted for the FM music increment
```

A different/changed input set fails before generation; it is not guessed to be a compatible edition. Future supported releases require explicitly reviewed input profiles. File hashes establish identity/compatibility, not proof of purchase or legal clearance.

Current dependency-version lock: CPython 3.12.6, Windows AMD64, NumPy 2.5.5, Pillow 13.0.0, SciPy 1.18.1. Tool modules are checked against source SHA256 values before and after the conversion; actual local stage imports are checked too. This pins source and dependency versions, not publisher signatures or a complete dependency-wheel attestation. Packaging/provisioning those dependencies is not yet a completed installer feature.

The worker performs:

1. Validate the recipe, source lock, dependency versions, original directory and all nine archive identities.
2. Extract each archive into its own new directory inside a unique job area; verify required track, racing-line, Shadow and cockpit members.
3. Export the original track and cars, including the guarded pre-exterior-pod Shadow body repair.
4. Generate the matching HD pair through guarded, pinned Real-ESRGAN inference; use CPU bicubic only when explicitly selected.
5. Generate the matching Shadow cockpit from the repaired track/glazing and original cockpit inputs.
6. Write the classic S1 driving data `MAP1_drive.json` with `tools/s1_drive_data.py` from the extracted car records, markers, racing lines, track data, layout, road blocks and car models (CPU only).
7. Write the original front end's assets into `frontend/` with `tools/s1_frontend.py` (below), in one guarded Real-ESRGAN inference job (CPU bicubic only when explicitly selected).
8. Write MAP1's original camera posts `MAP1_cameras.json` with `tools/s1_cameras.py` (below; CPU only).
9. Validate required output headers, nonempty geometry/path counts, Shadow revision marker, PNG integrity and HD provenance; check the driving data's format, version and track and that every source it names is an extracted member with the same SHA256; inventory every allowed generated sidecar.
10. Validate the front-end pack against its manifest (every file and hash, rectangles, menu object counts) and that its HD methods and backend identity are the selected recipe's; record its sources (every member of the five front-end archives plus `GEN/MENU.DTR` and the track palette `MAP1H/MAP1.COL`, each with its SHA256 and archive).
11. Check the camera posts' format, version and track, their posts and close-in codes, and that every source they name is an extracted member with the same SHA256.
12. Recheck originals, recipe and source lock; write deterministic `generation.json` evidence and native `content.json`, then publish the complete content directory atomically without activating anything.

Export/repair precedes HD generation in a clean directory, avoiding the existing repair-v1/HD-v2 sidecar ordering problem. The recipe does not re-run repair over a generated SCHD v2 pack.

## Original front end (S1-072 increment 0)

`tools/s1_frontend.py` converts the original front end's assets for the later increments that rebuild the intro, the attract overlays, the menus and the end screens on the GPU renderer ([inventory](S1_ORIGINAL_FLOW_INVENTORY.md#33-where-the-hd-assets-come-from-local-generation)). It writes `frontend/S1_frontend.json` (format `tse-s1-frontend`, version 1), which lists every file of the pack with its size and SHA256, and:

| Output | Content | HD method |
|---|---|---|
| `S1FE_atlas.png` | The three logos (LOGOH.SPR), the 28 menu sprites (MENUH.SPR: arrows, bars, the SCREAMER logos, the car side views) in the palette of the screen that shows them, and the glyphs of ATTRH.FNT and MENUH.FNT as shades (grey = shade / 15, alpha = coverage) | Sprites: Real-ESRGAN x4, colour (transparent texels bled) and coverage upscaled separately, coverage steepened into a crisp alpha. Fonts: `scale4x-shades` (below) |
| `S1FE_pic_<NAME>.png` | The 19 full-screen pictures, x4 (2560x1600) | Real-ESRGAN x4 |
| `S1FE_pic_<NAME>_ext.png` | Each picture's side extension: its own edge columns mirrored outward, blurred and darkened more with distance, 256 texels per side at the original resolution (enough for 2.4:1 at the picture's 4:3 display aspect); nothing is invented | Deterministic, original resolution (it is a blur) |
| `S1FE_menu.smnu` | The menu 3D objects in the engine's vertex layout (`SMNU` v1, documented in the tool): every face of LOD 0, one variant per texture-frame choice (the letter cube: 76 character frames, variant = code - 32; the cars: two paint jobs, frames 0 and 4), with the textures they use repacked into a compact atlas in the palette of the screen that shows them (letter cubes: the menu pages; cars and their shadow: the car page; maquettes: the track page) | |
| `S1FE_menu_hd.bin` / `.png` | Their HD texture pack (`SCHD` v2) | Real-ESRGAN x4 |
| `text/`, `tables/`, `sound/`, `music/` | The texts, `MENU.DTR`, every sound sample and the FM music files as extracted members, read at run time by later increments | none |

The manifest also holds the palettes (MENU.COL, the track palette MAP1.COL for the attract logos and credits, and each picture's own palette: the ramps the overlay colours text through), each sprite's original size, placement offset, palette and role, each font's height, first code, spacing and per-glyph width and atlas rectangle, the layout (640x400 at a 4:3 display aspect; the 320x200 set is not converted) and the method per kind. Screen positions of the elements are defined by each screen's code, not by these files: the increments that build the screens specify them.

**Fonts: an explicit pixel-art method.** The font shades are upscaled with Scale2x applied twice (`scale4x-shades`), not with Real-ESRGAN. This was decided by inspection on the owner's files (local evidence in `work/agent_s1_front/20261203_inc0/explore/compare_zoom.png`): at 18-60 pixel glyph heights the network rounded the corners, made straight strokes wavy and smeared the one-texel outline shade, while Scale2x keeps every shade exact (the ramp lookup depends on it), keeps the edges sharp and smooths the diagonals without new values. It is recorded in the manifest (`methods.fonts`) and is the same in both recipes; everything else keeps Real-ESRGAN by default.

**Letter-cube marks: an explicit method of the recipe (S1-072 increment 3b).** On the letter cube's character frames the network drew the tiny isolated dots of '.', ':' and ';' as a bright ring with a dark centre on the dim face and as a round disc on the bright face, where the original shows square dots (local evidence: `work/agent_s1_front/20261203_inc3b/punct/`). Recipes v8 / CPU v9 therefore name `frontend_methods.menu_letter_marks = scale4x`, passed to `tools/s1_frontend.py` as `--letter-marks scale4x` and recorded in the manifest (`methods.menu_letter_marks`; the receipt check requires the recipe's value): the isolated small marks of a frame (8-connected parts of its glyph, the texels that differ from the space frame by more than 16 levels, of at most 28 texels in a box of at most 7 x 5, away from the cube's rim: the full stop, the dots of : ; ! ?, quote ticks) are Scale2x-twice enlargements of their own texels over the recipe's enlargement (Real-ESRGAN or bicubic) of the blank cube around them, blended over the outer texel of a 2-texel margin. Everything else in every frame keeps the recipe's method; the historical recipes carry no such field and their frames are as the network made them.

**Race-screen art: an explicit method of the recipe (S1-072 increment 5a).** The S1 races started from the front end draw the original's start lights, end screen and PLAY AGAIN? from the pack: recipes v9 / CPU v10 name `frontend_methods.race_screen = gameh`, passed to `tools/s1_frontend.py` as `--race-screen gameh` and recorded in the manifest (`methods.race_screen`; the receipt check requires the recipe's value, and the receipt lists `GAME/GAMEH.FNT` and `GAME/GAMEH.SPR` of `GFX/GAME.DAT` as sources). The race screen's big font (`GAMEH.FNT/0`) joins the atlas as shades (scale4x, like every font) and its four start-light sprites (`GAMEH.SPR/0-3`, role `start_light`) in the race palette `MAP1.COL` through the recipe's sprite method. Only the 2D atlas and the manifest change; the historical recipes carry no such field and their packs have no race-screen art (the S1 races then keep the remaster's countdown and banners).

**Race-screen HUD art: a stage of recipes v10 / CPU v11 (S1-072 increment 5b).** `tools/hud_assets.py` writes `GAME_hud.png` (the HD atlas), `GAME_hud.bin` (its element table and MAP1's radar walls, 'SHUD' v2, read by the engine's `HudArt` next to the track) and `GAME_hud.json` (format `tse-s1-hud` v1: the methods, the elements, the two files' SHA256) from `GAME/IMPLET_H.PKC`, `GAME/IMPRES_H.PKC`, `GAME/GAMEH.FNT`, `GAME/GAMEH.SPR` (`GFX/GAME.DAT`) and `MAP1H/MAP1.COL`, `MAP1H/MAP1.MMP` (`GFX/MAP1H.DAT`): the labels, the outside-view rev counter and the radar's arrow and dot (`GAMEH.SPR/4-5`) in the race palette through the recipe's network (colour with bled transparent texels, the coverage mask upscaled on its own; one guarded inference, never a CPU fallback), the HUD's glyphs (faces 1-4 and 6 in their race-palette ramps) by scale4x like every font, the walls in metres. One source per element: the big font and the start lights stay the front-end pack's (the table holds no `spr_0-3`; the installer refuses one that does). The receipt names the table (`hud`), the generation receipt records its methods and sources; the installer reads the table as the engine does (every rectangle inside the atlas, the PNG of the table's size, the labels, rev counter and radar sprites present, the walls of the content's track) and the installed index lists it per track set (`hud`). Every other generated file is byte-identical to v9 / CPU v10's.

## Original camera posts (S1-072 increment 2)

`tools/s1_cameras.py` writes `MAP1_cameras.json` (format `tse-s1-cameras`, version 1): the track's trackside camera posts for the attract race (`attract`, from `MAP1/MAP1CAM.SPL`) and for the end-of-race and replay cameras of later increments (`replay`, from `MAP1/MAP1RPL.SPL`), read with the project's own spline parser. Each post is a single spline node; the posts are listed in the track's order (the nodes' links, which must form one loop), in engine metres (original units / 256, exact) with the post's number in the user's file and its close-in code, the last decimal digit of the stored height: 0 never, 1 always, 2 while the car moves away, 4 while it comes nearer (the codes' meaning was measured on the original running under DOSBox: [plan](plans/20261203_190423_s1_front_inc2_attract_cameras.md)). The height is kept whole, as the original's camera stands at the stored value. The engine reads the file with its own reader (`src/S1Attract.cpp`); the installer validates it with that reader and passes it through the content index (`cameras` of the track's set) to the S1 intro (`--s1-cameras`). Content generated before it stays installable; its intro keeps the stand-in chase view.

## Quality selection

Real-ESRGAN is the default, with a staged allowlist of verified executable/model files, GPU resource/process ownership checks and required inference provenance. See [the default backend contract](REALESRGAN.md). It never silently substitutes a cache, pack, other model or CPU algorithm.

For explicit CPU selection only, `hd_textures.py --cpu-upscale` produces an explicit bicubic x4 base directly from source texels, with the existing procedural material detail and reflection masks. It never calls Upscayl and rejects combinations with a supplied pack, cache or GPU model. The output metadata identifies the base as `cpu-bicubic`.

**CPU bicubic is not Real-ESRGAN quality or proof of visual equivalence.** It remains an explicitly selected alternative, not the product's default and not a failure recovery strategy. Neither recipe replaces the owner's current assets without the separate activation gate.

Stages run sequentially under isolated Python (`-I`, `-B`) from the trusted source directory. The trusted tool directory is the only project import path added. Numerical-library threads are limited to one, with Windows BelowNormal priority and affinity F0 (logical cores 4-7, the ones of them the process may use; on a machine with 4 or fewer logical cores, such as the test pipeline's runner, the upper half of the cores it may use, or all of them when it may use only 1 or 2). Dump/debug environment overrides are removed. A new job area ensures there are no ambient material packs; the HD full-resolution source directory is explicitly private and empty.

## Output and provenance

`content.json` uses the existing native `tse-local-content` schema. It inventories the SCRM, HD pair, cockpit, generated lights, the classic driving data (named by `driving_data`), every file of the front-end pack (`frontend/...`, its manifest named by `frontend`), the camera posts (named by `cameras`) and allowed metadata/mask sidecars plus `generation.json`. It records the original archive identities, recipe identity/hash, HD method and pending visual acceptance. No absolute source/output paths or runtime durations are included in deterministic content receipts.

`generation.json` records the toolchain/source lock, extracted-member hashes, actual stage imports and generated-file identities; its `driving_data` record gives the driving data's SHA256, format, version, track and source identities (each member with its SHA256 and the archive it was extracted from); its `frontend` record gives the pack manifest's SHA256, format, version, the method per kind, the counts and every source member with its SHA256 and archive; its `cameras` record gives the camera posts' SHA256, format, version, track, post counts and source identities. The driving data, the front-end pack and the camera posts are derived from the user's own files like every other generated asset: they stay local and are never committed or published. Logs and extracted intermediate data remain in the separate private job area. They are local evidence, not release payloads.

Two independent local builds are compared byte-for-byte, including both receipts. This establishes reproducibility for the measured toolchain/host and inputs, not an unconditional guarantee across all CPUs, operating systems or independently rebuilt dependency packages.

## Developer integration

With the pinned, reviewed numerical environment (not the minimal system Python):

```text
python -I -B tools/s1_generate.py --check-toolchain --upscaler-dir REVIEWED_RESOURCES
python -I -B tools/s1_generate.py --originals ORIGINAL_INSTALLATION --out NEW_CONTENT_DIRECTORY --upscaler-dir REVIEWED_RESOURCES
# Explicit alternative only:
python -I -B tools/s1_generate.py --quality cpu --originals ORIGINAL_INSTALLATION --out NEW_CONTENT_DIRECTORY
```

The output must not exist, its parent must exist, and input/output/resource trees must be separate. No package installation, network access or source-file overwrite happens automatically. The default explicitly uses guarded GPU inference from reviewed, pinned resources; CPU selection does not use a GPU.

The generated directory can be consumed directly by the native backend:

```text
tse.exe --install-stage REVIEWED_PACKAGE --local-content NEW_CONTENT_DIRECTORY --originals ORIGINAL_INSTALLATION --install-root ISOLATED_INSTALLATION
```

Staging does not activate. Native/headless tests, guarded visual acceptance and the explicit S1-005 deployment decision remain separate. See [native installation](INSTALLATION.md), [distribution policy](DISTRIBUTION_POLICY.md) and the [execution plan](plans/20261202_083410_safe_s1_generation.md).

## Tests

`test_s1_frontend.py` tests the front-end tool on an invented synthetic extraction: PCX, palette, sprite, font, 3DX and MLB parsing and their rejections, the pack's manifest, sprite palettes and placement, shade fonts and their metrics, pictures and extensions, menu objects (every face and variant, block positions, the HD pack covering every textured material), determinism, one guarded inference call for the default method and no CPU fallback. `test_s1_cameras.py` tests the camera-post tool on invented spline files (the links' order, metres, the close-in codes, the optional replay set, the rejections) and the stage's receipt record. `test_s1_frontend.py` also tests the letter marks on invented cube frames (which parts are marks, the square dot drawn over the blank cube, the method recorded only when chosen) and the race-screen art from an invented GAMEH font and sprite bank (face 0 and the first four sprites only, the race palette, the method recorded only when chosen, its members required only then). `test_hud_assets.py` tests the HUD stage on invented members (labels, rev counter, a seven-face font, a sprite bank, a palette, a wall map): the files and their manifest, the element table, no start lights, the walls in metres, the glyphs exactly scale4x through their ramp, determinism, the refusals and one guarded inference call; `test_s1_generate.py` the v10/v11 HUD stage (seven-stage order, the `hud` receipt records, a set claiming another method, a changed table, other sources or a missing set refused, v9/v10 kept and no longer selectable). `test_s1_generate.py` covers the v9/v10 recipe contract (the explicit `frontend_methods`: the letter marks and the race screen, the arguments passed to the front-end stage, a pack without one of the recipe's methods refused, an unknown method refused, the race screen's GAME members in the receipt, v8/v9 and v7/v8 kept and no longer selectable) and the camera stage (six-stage order, the `cameras` receipt records, rejection of another version/track, empty posts, unknown sources, a missing file and the v7/v8 recipe contract) and the front-end stage too (fixed stage order, the `frontend` receipt records, rejection of a pack claiming another method, a changed or unlisted file and the v6/v7 recipe contract), as well as the driving-data stage ( receipts, rejection of another version/track/format, an off-road racing line and sources outside the extracted inputs) . `test_s1_drive_data.py` tests the sidecar tool on synthetic data (version 4: invented OPPONENTS rows per difficulty file, their means and the rejections); `test_s1_generate.py` checks the `opponents` field of the generated driving data from invented difficulty files and refuses driving data without it. `test_safe_scrdat.py` uses synthetic DAT/LZW fixtures, including native no-replace races, lock-allocation failures, member-boundary truncation and aggregate limits. `test_s1_generate.py` exercises fixed stage order, pinned sources/dependencies, deterministic receipts, original/recipe changes during conversion, failure isolation and CPU-only HD generation. It also checks the worker's process affinity on invented masks (cores 4-7 when the process may use any of them, otherwise the upper half of its cores or all of 1-2; the same choice in `tools/check_s1_races.py` and `tools/check_shadow_contacts.py`), the mask actually set on the machine running the tests, and the v11/v12 recipe contract (v10/v11 differ only by the source hash of `tools/s1_generate.py`, kept and no longer selectable). Existing Shadow/launcher/race regressions run alongside them.

A fresh-export regression also removes a welding-collapsed zero-area face before strict glazing classification. It does not relax the verified-window guard; nondegenerate glass outside the window patches remains rejected. Fresh-shell missing normals are also derived from nondegenerate face winding before strict bonnet validation; invalid geometry is rejected rather than assigned fabricated normals. Existing repaired-asset upgrade paths are unchanged.

## Historical CPU validation

The earlier 2026-12-02 CPU v1 pass completed 152 tests without failures/errors/skips. Two independent original-input builds (about 147 and 149 seconds) produced byte-identical results for all 12 files, including receipts. Native installation/menu/race and all five contact cases pass. A separate guarded renderer check produced `docs/videos/20261202_094642_s1_local_generation.mp4` (15 seconds, 1920x1080, encoded 60 fps); frames at 1/7/13 seconds were inspected. Generation itself used no GPU. Nine protected original/working files remain unchanged after all validation. The exact candidate, initial failures/fixes, hashes and limits are recorded in the execution plan; owner visual approval and actual working-version activation remain pending.
