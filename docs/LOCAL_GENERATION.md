# Safe local S1 generation

## Product contract

Users launch `bin\tse.exe`. [First-run setup](INSTALLATION.md#generate-and-install) prepares the pinned tools, runs the worker and installs the results. The commands below are for developer testing.

The default recipe **`s1-tracks-shadow-realesrgan-v106`** builds all six
circuits in both directions, seven fitted cars and the shared S1 front end.
Missing resources or failed inference stop [Real-ESRGAN](REALESRGAN.md)
generation. The explicit CPU option uses `s1-tracks-shadow-cpu-v107`.
Both recipes generate the same twelve layout names and six shared HD packs.
They also build one 4096 × 3072 sky per circuit from its own exported
panorama. The `sky` stage uses the same CPU method with either recipe.
It keeps the horizon and extends the cloud cover over the camera. Forward
and reverse races share `<forward>_skyhd.png`. A missing or invalid sky
stops generation. Earlier installations keep their existing sky until
you generate new content.

The recipe, `generation.json` and `content.json` share a top-level
`ready_cars` array of ordinary model indices. These indices refer to body
owners in the race file. Each declared model needs a rebuilt body, a
cockpit with drawable parts and automatic driving data on every layout.
A model can have both paint jobs and appear as a rival before it qualifies.
The current recipes declare all six ordinary models. They also build
the championship prize car and its centred cockpit, keeping the existing
unlock in the player's profile. Older installations keep their declared
roster until setup generates the new content.

The cockpit stage fits each cabin, its controls and the driver to that
car's body. It positions the interior mirror where there is a rear window.
After HD classification, generation fits the exterior mirrors using the
driver's eye and the window surrounds. Their housings can break away in a
collision. Separate contact surfaces preserve the original driving shape
as the visible panels change. The Tiger retains its original rims and artwork.
On five other cars the reverse side of the original rim picture now
follows the same cut-out as the front. The six fitted cabins position the
steering column and driver's hands using the measured dial locations.
The reference car keeps the original faces and uses independent gear
lamps. HD materials apply automatically to supported fitted bodies.
For comparison, `--no-car-finish` switches off these surface details and
`--no-hd` switches off the HD textures as well.

Both recipes add the owner's LOW scenery layout to each track in an optional SLOD
chunk. Run setup again with the original low and high graphics archives for
this change. Existing tracks without the chunk keep the shorter view distance
and hide moving scenery on LOW. MID and HI retain their existing layouts.
Each layout carries [rival pace data](#rival-pace) for the difficulty files
and markers in that direction.
Each pack includes the [second paint for all paired cars](#manual-paint).
Both use the measured driving walls to keep trees clear of the road and put
street lamps on reachable shoulders. Each interior mirror aims through
its own rear opening. The edges of the housing can fall outside narrow
views. In the cockpit, pause to adjust the seat and mirrors for that car.
Run setup again to regenerate these assets from an
earlier installation. Updating the engine alone changes animation playback
and viewing distance.

### Earlier revisions

v70 and CPU v71 restored the original faces and illuminated gear lenses
on the reference cockpit. The v72 and CPU v73 recipes add switched gear and
engine status artwork to the measured panels of the remaining cars.
The v74 and CPU v75 recipes keep low symbols clear of the steering column.
The v76 and CPU v77 recipes fit the outlet beside the Shadow instruments from the
original dashboard artwork. Round lamps use their active gear sprites over
the unlit lens. The v78 and CPU v79 recipes fit the steering assembly to keep the
live gear marks visible from the default driving position.
The v80 and CPU v81 recipes join the five side-seat door panels to the dashboard
and window seals. Flat door trim carries material tags for HD shading.
The v82 and CPU v83 recipes keep the centre stack behind the lower lip of a
dashboard vent where their measured outlines overlap.
The v84 and CPU v85 recipes leave room for the passenger-side controls at
the front of each fitted door.
The v86 and CPU v87 recipes close the Shadow front fenders above the moving tyres.
The v88 and CPU v89 recipes round the tyre shoulders on all seven cars,
shape the Shadow front arches around the steering sweep and straighten
the Yankee bonnet artwork. The original hubs, support widths and contact
surfaces remain.
The current recipes include race samples' playback tables and ambient sound
locations in the local front-end pack. Regenerate to enable spatial race
audio. Older packs keep the existing engine and course cues.
The v100 and CPU v101 recipes preserve the arrows on both sides of chevron boards.
Regenerate content to see the corrected signs in an existing installation.
The v98 and CPU v99 recipes keep the Rising Sun controls visible beside the
instrument surround.
The v96 and CPU v97 recipes smooth the upper edge of the Hammer instrument
surround where it meets the wood panel.
The v94 and CPU v95 recipes shorten the exposed steering column in the Shadow
and adjust the driver and arm reach to match the wheel.
The v92 and CPU v93 recipes blend the Shadow front arches into the nose and keep
the painted wheel opening aligned with the new lip.
The v90 and CPU v91 recipes position the revised exterior mirror feet
so the opaque body panel supports the entire edge of each gasket.
The mirror glass and its aim stay unchanged.
v68 and CPU v69 fitted the wheel and grip around the original dial locations.
v66 and CPU v67 covered the exposed back faces on five spinning hub images.
v64 and CPU v65 revised the dashboard surrounds, window trim and mirror aim.
v62 and CPU v63 introduced fitted cockpits for all seven models.
v60 and CPU v61 preserved the original driving contacts under the rebuilt panels.
v58 and CPU v59 classified the two paint groups from visible triangles.
v56 and CPU v57 fitted exterior mirrors after the HD stage.
v54 and CPU v55 recorded the paint inventory independently of the unlocked cars.
v52 and CPU v53 updated the reference body, driver and interior.
v46 and CPU v47 recorded which models were ready for installed play.
v44 and CPU v45 added shared high-resolution skies.
v42 and CPU v43 added the sparse LOW scenery layout.
v41 and CPU v42 added individual rival pace and marker data.
v40 and CPU v41 added the second paint for the paired rival bodies.
v39 and CPU v40 added the installed player's second paint and matching cockpit.
v38 and CPU v39 added two alternate model sets to ordinary race layouts.
v37 and CPU v38 added checkpoint times for the two special modes.
v36 and CPU v37 added course objects.
v35 and CPU v36 tilted the cabin mirror down to show trailing traffic.
v34 and CPU v35 centred the cabin mirror and refitted its reflection.
v33 and CPU v34 revised roadside placement and raised the cabin mirror.
v32 and CPU v33 removed the GPU process inventory and kept device resource checks.
v31 and CPU v32 added the six reversed circuits.
v30 and CPU v31 added moving models and their poses. v29 and CPU v30
generated the six forward tracks with HD animated materials.

v28 and CPU v29 introduced the ordered receipt and per-circuit HUD
converter. Both still generated a single circuit. v5/v6 (CPU) added the classic S1 driving data (`MAP1_drive.json`); v6/v7 (CPU) added the original front end's assets (`frontend/`, S1-072 increment 0, below); v7/v8 (CPU) added MAP1's original camera posts (`MAP1_cameras.json`, S1-072 increment 2, below); v8/v9 (CPU) name the letter cube's marks method explicitly (`frontend_methods.menu_letter_marks = scale4x`, S1-072 increment 3b, below), which changes only the menu objects' HD image and the pack manifest, and write the driving data's version 4: the opponents of each difficulty file (`opponents`: the mean max_spd and accel of each MAP1A..E.DTR's OPPONENTS rows, for the S1 races' DIFFICULTY); v9/v10 (CPU) add the race screen's art to the front-end pack (`frontend_methods.race_screen = gameh`, S1-072 increment 5a, below), which changes only the 2D atlas and the pack manifest; v10/v11 (CPU) add the race screen's HUD art (`GAME_hud.png`, `.bin`, `.json` next to the track, S1-072 increment 5b, below) as a stage after the others; v11/v12 (CPU) differ from v10/v11 (CPU) only by the pinned source hash of `tools/s1_generate.py`, whose process affinity now fits machines with 4 or fewer logical cores (below), and every generated file is byte-identical to theirs; v12/v13 (CPU) differ from v11/v12 (CPU) only by the pinned source hashes of nine tools whose comments and docstrings no longer name addresses or routines of the original executables (clean room: `tools/flipbook.py`, `lzw.py`, `physics_decode.py`, `scrdat.py`, `scrmap.py`, `scrspl.py`, `scrspr.py`, `surfaces.py`, `waterfalls.py`) and of `tools/s1_generate.py` (its defaults), and every generated file is byte-identical to theirs; v13/v14 (CPU) differ from v12/v13 (CPU) only by the pinned source hashes of the Shadow's identity guards, which compare the car's wheels with the wheel pivots of its own model in the user's extraction (`MAP1H/AUTO00.3DX`) instead of numbers written in the code (`tools/repair_shadow.py`, `shadow_interior.py`, `scr3d.py` and the callers `export_track.py` and `cockpit3d.py`), and of `tools/s1_generate.py` (its defaults), and every generated file is byte-identical to theirs; v14/v15 (CPU) differ from v13/v14 (CPU) only by the pinned source hashes of ten tools whose comments and docstrings describe the original's content in general terms, without values or names from the game's data files (`tools/crowd3d.py`, `export_track.py`, `flipbook.py`, `ground_fill.py`, `physics_decode.py`, `props3d.py`, `scrtrack.py`, `street_lamps.py`, `vegetation3d.py`, `waterfalls.py`; `physics_decode.py`'s own look-alike notes, written only to its own `cars.json`, also name no real car makers), and of `tools/s1_generate.py` (its defaults), and every generated file is byte-identical to theirs; v15/v16 (CPU) differ from v14/v15 (CPU) only by the pinned source hashes of six tools in which the Shadow's remaining per-car values are found by rules or read from the user's files instead of written in the code (the wheel-arch backing by its model's body flag, the windows from its own model's reflection faces, the bonnet panels over its own front tyres, the name on its dials from `LOCAL/CARDAT.TXT`) (`tools/cockpit3d.py`, `export_track.py`, `repair_shadow.py`, `shadow_bonnet.py`, `shadow_glazing.py`, `shadow_interior.py`), and of `tools/s1_generate.py` (its defaults), and every generated file is byte-identical to theirs; v16/v17 (CPU) keep the Shadow's bonnet texture as the original paints it: `tools/repair_shadow.py` no longer paints over the vent painted on the bonnet's texture (the bonnet's 3D panels stay; `tools/shadow_bonnet_texture.py` is removed and no longer pinned), so the bonnet's texels in `MAP1.scrm`'s atlas and in the HD image made from them are the original's, upscaled like the rest, and the paint, accent and driver-suit colours the cockpit stage samples from the car's texture move by one or two units per channel (some vertex colours of `MAP1_cockpit.bin` and those colours in `MAP1_cockpit.json`); the geometry and every other generated file are byte-identical to v15/v16's (CPU); v17/v18 (CPU) differ from v16/v17 (CPU) only by the pinned source hashes of the tools that recognise the track's see-through objects (signs, cut-outs, fences, crowd strips, cacti, lamp posts), stands and tunnel pieces by rules on their shape, texels and placement instead of tables of their names (`tools/props3d.py`, `crowd3d.py`), of the physics decoder, which labels its per-difficulty rows by the difficulty file's letter or their position instead of the menu's words (`tools/physics_decode.py`), and of `tools/s1_generate.py` (its defaults), and every generated file is byte-identical to theirs; v18/v19 (CPU) differ from v17/v18 (CPU) only by the pinned source hashes of the tools that recognise the plants (their kind, their snow and the style of a forest strip), the original lamp posts and the stands the street lamps keep clear of or light by rules on their shape, texels and placement instead of tables or parts of their names (`tools/vegetation3d.py`, `trees.py`, `street_lamps.py`, `crowd3d.py`, `export_track.py`), and of `tools/s1_generate.py` (its defaults), and every generated file is byte-identical to theirs; v19/v20 (CPU) differ from v18/v19 (CPU) only by the pinned source hashes of the cockpit tools, which measure each gauge (its pivot, its face's radius, the angles of its zero and full-scale marks and its full scale) on the user's own cockpit picture instead of reading per-car tables written in the code, and whose note on the Shadow's camera in the cockpit report names no real car (`tools/cockpit3d.py`, `dash3d.py`), and of `tools/s1_generate.py` (its defaults): `MAP1_cockpit.bin` is byte-identical and `MAP1_cockpit.json` differs only by that note; v21/v22 (CPU) differ from v20/v21 (CPU) only by the pinned source hashes of the cockpit tools, which measure round 1's binnacle (the instrument hood as a rounded rectangle, used only by `tools/cockpit3d.py --round1`, which the generation does not build) on the user's own cockpit picture instead of reading per-car tables written in the code (`tools/cockpit3d.py`, `dash3d.py`), and of `tools/s1_generate.py` (its defaults), and every generated file is byte-identical to theirs; v22/v23 (CPU) differ from v21/v22 (CPU) only by the pinned source hashes of the cockpit tools, which measure the dash's shape in the cockpit picture (round 2's instrument cluster outline, the dash lip's skipped columns, the material bands' rows and the canopy's line) on the user's own cockpit picture instead of reading per-car tables written in the code (`tools/cockpit3d.py`, `dash3d.py`), and of `tools/s1_generate.py` (its defaults), and every generated file is byte-identical to theirs (the generation builds only the Shadow's own interior); v24/v25 (CPU) differ from v23/v24 (CPU) only by the pinned source hashes of the cockpit tools, in which the materials take their colours and texture samples from regions measured on the user's own cockpit picture instead of sample boxes written in per-car tables, and whose per-car comments describe the pictures without their painted texts (`tools/cockpit3d.py`, `dash3d.py`), and of `tools/s1_generate.py` (its defaults), and every generated file is byte-identical to theirs. Apart from that bonnet artwork and those cockpit colours, the MAP1 HD/geometry payload, the rest of the driving data, the camera posts and every other front-end file are unchanged. Recipes generate from original archives, not a previously repaired SCRM or cached HD pack. World, Screamer 2 and Rally remain frozen.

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

The two recipes lock archive identities, tool hashes, dependency versions
and front-end methods. The default profile also pins the upscaler and
model. Compare `generation.json`'s `recipe_sha256` with the appropriate file.

| Recipe file | SHA-256 |
| --- | --- |
| [`s1_tracks_realesrgan_v102.json`](../tools/recipes/s1_tracks_realesrgan_v102.json) | `cb5db498c05bf3284e3aa46e5a8d98f9790ed3e47a0cd2be407f50615ca57d89` |
| [`s1_tracks_cpu_v103.json`](../tools/recipes/s1_tracks_cpu_v103.json) | `75121f21b7d92edfd1ca85dbaac1a6c64534a836eb2bb6152731a473f3857f14` |

Each circuit needs four archives. In the paths below, n runs from 1 to 6.

```text
DATA/MAPn.DAT    forward markers, racing lines, difficulty tables, camera posts and race props
DATA/MAPnI.DAT   reverse markers, racing lines, difficulty tables, camera posts and race props
GFX/MAPnH.DAT    shared geometry, layout, car and prop models, materials, palette and radar
GFX/MAPnL.DAT    low-detail scenery placement and mesh matching for both directions
GFX/GAME.DAT     cockpit
DATA/GEN.DAT     car records (CARS.DTR), added in v5/v6 for the classic driving data; menu tables (MENU.DTR)
GFX/GRAF.DAT     front end (v6/v7): pictures (MENU1-4H, LOAD1-6H, CHAMP0-7H, NETH .PCX), logos and menu sprites (LOGOH/MENUH.SPR), fonts (ATTRH/MENUH.FNT)
GFX/MENU.DAT     front end (v6/v7): the menu 3D objects (ALETTER, AAUTO00-06, ASHADOW, AMAP1-6 .3DX), MENU.MLB, MENU.COL
DATA/LOCAL.DAT   front end (v6/v7): the texts (ATTR, CARDAT, CHAMP, GAME, MENU, SCORE, TRACKDAT .TXT)
DATA/SOUND.DAT   front end (v6/v7): the sound samples (.RAW), extracted for the later audio increments
DATA/MUSIC.DAT   front end (v6/v7): the FM music (MUSIC1-7.HMP, MELODIC/DRUM.BNK), extracted for the FM music increment
```

### Known editions

The verified reference is **Screamer (1995), GOG**. These SHA-256 values identify the
31 archives used by both active recipes. Each match also requires the recorded byte
count. Other releases with identical inputs pass the same checks.

| Archive | SHA-256 |
| --- | --- |
| `DATA/MAP1.DAT` | `b4f6bcd0833f8782cce0e55702e7d233cc00f8a9ad6a3091253384d91864f2df` |
| `GFX/MAP1H.DAT` | `2d4c9e308a9856b0e77b1d1c8a9487a72b1aba70bf3a2757bcb9ef5efe25e861` |
| `DATA/MAP2.DAT` | `22816aebfd064e4bdebb57265fa6c345d3fea1d728bcd9a6d31aa15d20152fee` |
| `GFX/MAP2H.DAT` | `56017a5c989a05bd80768b8628805e4a451aca628ba7e6f0f3c6be366915344f` |
| `DATA/MAP3.DAT` | `938b602f33387f36b62a58cdb341d3a4dece124c916214150cfa3e02731cb481` |
| `GFX/MAP3H.DAT` | `d9a07fc578342797551b3dda20afc2d7308363ccc7afdf989f7480f99c7e92a7` |
| `DATA/MAP4.DAT` | `adfaec88471862627bf2b87980a70e68bdb2ac4ca617a761cc787f7ebd8f8d8a` |
| `GFX/MAP4H.DAT` | `e06e6c73675612cf0103aee2303928c84ba7db446951e419ee81103879c39b66` |
| `DATA/MAP5.DAT` | `22778219283864e2e81b9ab65c98ab95c5881675f281683d8bd72a806d91eb29` |
| `GFX/MAP5H.DAT` | `23ff7601c2c422f9a5facc5b6fd03649112a1559c791085fa75974a5bc815b64` |
| `DATA/MAP6.DAT` | `34c17f10bd55b5e1e7380d6df84f096083fbd32d45681185caa41d657df45e05` |
| `GFX/MAP6H.DAT` | `7ed452ad0d6c7188e67e804f659d7a55d87170050fb1325ce472d1c8c27ec359` |
| `DATA/MAP1I.DAT` | `5fda2ba4dd622d109cad9ba9932a9b7dfbf3216e9120161ec7bc7df476dbbe94` |
| `DATA/MAP2I.DAT` | `4472f736c7ad69654ee30882194409c7d1a824d0c5f3b2450ed2309af607d32f` |
| `DATA/MAP3I.DAT` | `43b3974a40d86a5a4ec9ab4a9205b56822b404c1d9b3c356da3700c053632d41` |
| `DATA/MAP4I.DAT` | `1589a738ea0c6cab399c30ed6edec3676e203f1af4ab3a9ce36ba16d085b59fd` |
| `DATA/MAP5I.DAT` | `8594ecb4fcdace92ff40bfe964e4cf58bf6e0c09aeb9ecf564e98c66208c8eeb` |
| `DATA/MAP6I.DAT` | `19ed2400bf464b00f941ff81d813d26821127cae069ef88316b85ccdd6d4e3d6` |
| `GFX/MAP1L.DAT` | `66c1a4c2d5f241cf4162b44a45c6b2fea8e3300e48d67ea59a8236d20b0a523a` |
| `GFX/MAP2L.DAT` | `9e06237a3f724bd378b4137e7fa2b699961185f056143f7aa4570430f7f1f47d` |
| `GFX/MAP3L.DAT` | `8c1b5bc237d284118b47b5c5cc5f7d85b9a14052859a88614ac39bb8c49a0986` |
| `GFX/MAP4L.DAT` | `bee6b2c83a1eec2e98df223d72fe6e467f51e51095beea4512c3c46b250dddec` |
| `GFX/MAP5L.DAT` | `4ab0de166be4432da27f33488f3ff3db753d4bdfa57c0cdd6b3adc6d3265cdc1` |
| `GFX/MAP6L.DAT` | `0bd89f4f96abb8ee1b6176a379c664e010f0399f55191ba1296aab2c7744cb9d` |
| `GFX/GAME.DAT` | `3868ed8ecf3ef0a9f063e4fb7574abe83cf939f46cc85e2e21e4779c116819c5` |
| `DATA/GEN.DAT` | `60d26d7f7ec1e11885a7f8025113bf82e0934372120cc383e1be806573c75ceb` |
| `GFX/GRAF.DAT` | `a2808c4da16cb86a734fcbbb242bb3b52d6aefad79b9d0a66f92b71d991a9431` |
| `GFX/MENU.DAT` | `dd3d413cfdd633efafafc564e3096ba503e8f7025479d355c0701ea79952f985` |
| `DATA/LOCAL.DAT` | `48b6434bd2b83da374561fda1581fed272218bfa78cba01af38b66cfd3ec2ec7` |
| `DATA/SOUND.DAT` | `0caeb5a520c1b0d03d69a615a963de8572a782e0d49c51923d13f56cd27d7d86` |
| `DATA/MUSIC.DAT` | `3cb0be65a5c83ef650e36e9a94ea313ed53cf3968f6db466ef49ca432c0c0ccc` |

**Trying another edition.** If the archive directories are readable but their bytes
differ, setup lets the user explicitly try the copy. The worker reports each differing
archive in its log. It uses the actual SHA-256 values and sizes in the receipts and
marks the edition as `unverified` in `generation.json` and the installation recipe.
Missing required members, invalid archive structures, decoding errors, source changes
and invalid outputs stop publication. Activation and rollback keep their usual checks.

**Reporting a result.** Add a comment to [issue #13](https://github.com/danmigdev/the-screamer-experience/issues/13)
with the release tag, edition and language, archive names and hashes that differ,
GPU model and driver, generation method, the GPU shown by setup and whether generation,
installation and launch succeeded. For failures, include the stage and a short error
message. Omit local paths, hardware identifiers, game files, raw logs and generated content.

After successfully installing an unverified copy, look in
`%LOCALAPPDATA%\The Screamer Experience\installation\versions\<release>\content\generation.json`.
The `edition.differing_archives` list names the files to look up in `inputs`. If setup
stopped during conversion, check `%LOCALAPPDATA%\The Screamer Experience\generation\generation.log`
before retrying. Share only the relevant details above.

Before adding a verified edition, compare the affected archives with the reference,
including required member names and decoded identities. Check generated files, installation
and an actual launch. Record the differences and evidence in the issue. A successful
best-effort run leaves the reference list unchanged.

### Worker checks

The worker requires CPython 3.12.6 on Windows AMD64 with NumPy 2.5.5, Pillow 13.0.0 and SciPy 1.18.1. Setup checks the archive hashes. The worker checks tool source hashes before and after conversion and verifies the local imports at each stage. For Real-ESRGAN, use the directory printed by `tse.exe --install-realesrgan` as `REVIEWED_RESOURCES` below.

The worker follows these steps.

1. Check all 31 archives, recipe and source identities, required members,
   dependency versions and extraction limits. Extract into a new job area.
2. Build all forward circuits. Each job runs `export` (including the selected
   body repair), `sky`, `cockpit`, `hd`, `drive`, `scenery`, `cameras`, `hud` and `props` in order.
3. Once all six succeed, build the reverse layouts. Each job runs `reverse`,
   `drive` and `cameras`.
4. Build the shared `frontend` pack once. Check every layout, sidecar and
   shared asset, including the selected image method and backend. Recheck
   input and source identities before writing the receipts.
5. Publish the directory atomically. Activation is a separate installation step.

Up to two layout jobs can run together. Only one stage at a time can use the GPU.
Each stage writes `<stage>.log` and `<stage>_imports.json` under `logs/MAPn/` or
`logs/MAPnI/`. The shared stage writes directly under `logs/`.

### Reverse layouts

`tools/s1_reverse.py` checks the forward SCRM's racing lines against the
forward archive and road geometry. It replaces only those lines using
`MAPnI/MAPnOPP.SPL` and the same road height sampler. All other bytes,
including trailing chunks, stay intact. The reverse archive retains the
forward member names. The driving and camera tools read the reverse
directory for the markers (`MAPn.MRK`), tables and camera paths
(`MAPnCAM.SPL` and `MAPnRPL.SPL`).

Both directions use `MAPn_hd.bin`, `MAPn_hd.png`, `MAPn_hd_materials.json`,
`MAPn_hd_paint.bin` and the optional `MAPn_hd_panes.png`. A stale
`MAPnI_hd*` file stops conversion.
The reverse layout gets its own cockpit, optional lights and [HUD](#per-track-huds).
The converter checks that `MAPnDAT.DTR` and `MAPnANM.SPL` agree across
both archives and verifies the forward motion and pose files against their
sources before writing each with the reverse identity. See the
[file list](INSTALLATION.md#ordered-track-sets) and
[commands for one pair](DEVELOPING_WITH_YOUR_COPY.md#4-iterate-on-individual-stages).

### Rival pace

`tools/s1_drive_data.py` writes version 5 of each layout's `_drive.json`.
For each difficulty file A through E, `opponents[].drivers` keeps the
OPPONENTS rows in source order, including repeated speeds and shorter grids.
The speed and skill fields use metres per second. Acceleration and braking
use metres per second squared. The final coefficient `sband` keeps its
original scale. The receipt check compares the row count and the two
version 4 means against the individual entries.

Each `zones[].pace` holds the corresponding marker's dimensionless multiplier.
It can exceed one. The slide factor `k` remains independent. Reverse layouts
use their own marker and difficulty files. The engine can still open version
3 and 4 sidecars. Run setup again to populate the individual inputs.

### Manual paint

The cockpit stage reads both sets of frames for each body with automatic
and manual entries in the driving table. Single entries keep their only
paint. The second group uses the same
lamp state as the first. The ordinary scene atlas already contains the
texels. The HD stage scales the extra tiles with the same method as
the other materials. Both directions share the forward HD pack.

The cockpit stage also resamples the paint and accent colours used by the
steering wheel and driver. It checks that all other cockpit data stayed
identical. The inventory includes one `MAPn_hd_paint.bin` per forward
course. Earlier tables containing only the player's colours still work.
Regenerate content to add the other [opponent paints](plans/20261217_203042_rival_paint_generation.md).
The version 2 paint table identifies the cockpits with paired entries by a
bit mask. Selecting a manual entry can change only the colours of that
car's vertices. A single-entry car always uses the base paint. Generation
checks the same set of entries in both directions on every circuit.

The SPNT v1 header contains the four-byte magic, version, forward layout
in eight zero-padded ASCII bytes, cockpit model ordinal, scene atlas width and
height, material count, cockpit vertex count and colour change count.
Numbers are unsigned little-endian 32-bit words. Each material record
holds the original texel address, packed texture size and alternate
address. The list is ordered by source address and size across all
paired bodies. Generation rejects conflicting mappings and source keys
shared by different bodies. Each colour change holds the vertex index in the cockpit file,
original packed RGBA and new packed RGBA. See the [generation checks](plans/20261217_201513_manual_paint_generation.md).

### Race props

The `props` stage reads each direction's own normal, cone and slalom points
and gate markers. It stores both sets of results separately as
`MAPn_props.bin` and `MAPnI_props.bin` (SPRP v3). The header is followed by
five little-endian floats giving the checkpoint refill in seconds, one
per difficulty file, from the fourth TRACK_DATA field. The model table
stores the three source columns in separate blocks with the same row
order. The ordinary layout can select a replacement column without
moving any placement. Cone and slalom layouts use the regular column.
Each file includes a compact group of HD tiles. The selected recipe scales the
tiles once for the pair, using the same materials, gutters and verified
backend as the track. The existing track geometry and HD files stay unchanged.

Earlier installations can still run without props. SPRP v1 supports ordinary
races and v2 also supports the special layouts. Regenerate content to enable
the [alternate model columns](plans/20261217_143146_alternate_prop_sets.md).
See the [original format and checks](plans/20261217_131525_s1_prop_layouts.md).

### Roadside clearance

The exporter's `--roadside-clearance` option measures ground height and
the road-facing side of each wall. Both vegetation modes share corrected
trunk positions and align grouped trees with their source orientation if
the generated rotation crosses a wall. Freestanding street lamps stand
just beyond the asphalt on grass or dirt. The planner checks the base
against the visible ground, the racing lines and the same walls used for
knockdowns. It tries nearby positions along that side of the road when
space is tight. Where there is no reachable shoulder, the planner can use
a lantern on an existing facade. Stand floodlights and tunnel fixtures
use their own mounting rules. The driving surfaces and walls stay unchanged.

### Moving models

The exporter's `--scenery-poses` switch records the placed model
parts with pose sequences in `MAPn_poses.bin` (SPOS v1). The
`scenery` worker converts ANIMATIONS and the linked ANM splines
into `MAPn_motion.bin` (SMOT v1). Both use the matching track
geometry and atlas. The installer checks the track name, index
ranges, frame records and atlas dimensions with the game readers.
Old content without either file remains supported.

The first recorded race frame starts the scenery clock. It advances
during the countdown, follows the replay position and stops with the
race. The renderer interpolates between pose keys on every frame, including
the last-to-first interval. Linear translation and shortest-arc rotation
preserve the recorded pace. DETAIL LOW removes moving models. MID limits
their distance to the chosen view depth. HI keeps them visible to the same
far plane as the static track, including in reflections.
Use `--s1-detail 0`, `1` or `2` for direct checks.

### Animated materials

The export uses `--no-surfaces`, `--no-terrain-blend` and
`--no-waterfalls`. The material frame table is enabled in both quality
profiles. Each occurrence of a frame has a record in the HD table.
Repeated frames reuse an atlas rectangle and retain their place in the
sequence. The JSON material index points to the first HD record,
including its animation flag and frame count. The worker verifies
the order against the SCRM and checks the record bounds and PNG size.
The renderer blends adjacent texture frames at the display rate, using
the same scene clock for HD and standard textures and reflections. For a
reference comparison, `--original-anim` keeps the original steps for texture
frames and 3D poses. `--no-anim` freezes animated textures on the first frame.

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

Real-ESRGAN is the default. The worker verifies the backend and model,
checks GPU resources and monitors the process it starts. It records which
backend ran each inference. See [the default backend contract](REALESRGAN.md).
The worker never silently substitutes a cache, pack, other model or CPU algorithm.

For explicit CPU selection only, `hd_textures.py --cpu-upscale` produces an explicit bicubic x4 base directly from source texels, with the existing procedural material detail and reflection masks. It never calls Upscayl and rejects combinations with a supplied pack, cache or GPU model. The output metadata identifies the base as `cpu-bicubic`.

**CPU bicubic is not Real-ESRGAN quality or proof of visual equivalence.** It remains an explicitly selected alternative, not the product's default and not a failure recovery strategy. Neither recipe replaces the owner's current assets without the separate activation gate.

Each stage runs under isolated Python (`-I`, `-B`) from the trusted source
directory. The trusted tool directory is the only project import path added.
Numerical libraries use one thread. Workers use Windows BelowNormal priority
and the permitted logical cores in affinity mask F0 (cores 4 to 7). On a
machine with four or fewer logical cores they use the upper half of the
permitted cores, or all of them if only one or two are available. The worker
removes dump and debug environment overrides and uses a new job area with
a private, empty HD full-resolution source directory.

## Output and provenance

`content.json` uses [`tse-local-content` schema 2](INSTALLATION.md#ordered-track-sets).
The `tracks` list names `MAP1` through `MAP6`, then `MAP1I` through `MAP6I`.
The inventory covers each generated file once, including shared HD assets,
optional lights, metadata and masks, the shared `frontend/` pack and `generation.json`.
The receipt also records original archive identities, recipe identity and hash,
HD method and pending visual acceptance. It omits local paths and run times.

`generation.json` uses `tse-generation-evidence` schema 1. Its ordered `tracks`
entries identify the driving data, motion, poses, props, camera posts and HUD for each
layout. The shared `frontend` entry identifies the pack manifest, methods and
source members. The evidence includes the toolchain and source lock, extracted
member hashes, actual stage imports and the generated file hashes before either
receipt was written. Logs and intermediate files stay in the private job area.
Keep all game-derived files local.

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

`test_s1_reverse.py` checks distinct forward and reverse racing lines, preservation
of the forward export, shared HD files and rejection of mismatched inputs.
`test_content_index.py` covers layout pairing and receipt order. The
[developer workflow](DEVELOPING_WITH_YOUR_COPY.md) includes native scenery
checks and menu scripts for an installation made from your own copy.

`test_s1_frontend.py` tests the front-end tool on an invented synthetic extraction: PCX, palette, sprite, font, 3DX and MLB parsing and their rejections, the pack's manifest, sprite palettes and placement, shade fonts and their metrics, pictures and extensions, menu objects (every face and variant, block positions, the HD pack covering every textured material), determinism, one guarded inference call for the default method and no CPU fallback. `test_s1_cameras.py` tests the camera-post tool on invented spline files (the links' order, metres, the close-in codes, the optional replay set, the rejections) and the stage's receipt record. `test_s1_frontend.py` also tests the letter marks on invented cube frames (which parts are marks, the square dot drawn over the blank cube, the method recorded only when chosen) and the race-screen art from an invented GAMEH font and sprite bank (face 0 and the first four sprites only, the race palette, the method recorded only when chosen, its members required only then). `test_hud_assets.py` tests the HUD stage on invented members (labels, rev counter, a seven-face font, a sprite bank, a palette, a wall map): the files and their manifest, the element table, no start lights, the walls in metres, the glyphs exactly scale4x through their ramp, determinism, the refusals and one guarded inference call; `test_s1_generate.py` the v10/v11 HUD stage (seven-stage order, the `hud` receipt records, a set claiming another method, a changed table, other sources or a missing set refused, v9/v10 kept and no longer selectable). `test_s1_generate.py` covers the v9/v10 recipe contract (the explicit `frontend_methods`: the letter marks and the race screen, the arguments passed to the front-end stage, a pack without one of the recipe's methods refused, an unknown method refused, the race screen's GAME members in the receipt, v8/v9 and v7/v8 kept and no longer selectable) and the camera stage (six-stage order, the `cameras` receipt records, rejection of another version/track, empty posts, unknown sources, a missing file and the v7/v8 recipe contract) and the front-end stage too (fixed stage order, the `frontend` receipt records, rejection of a pack claiming another method, a changed or unlisted file and the v6/v7 recipe contract), as well as the driving-data stage ( receipts, rejection of another version/track/format, an off-road racing line and sources outside the extracted inputs) . `test_s1_drive_data.py` tests the sidecar tool on synthetic data (version 4: invented OPPONENTS rows per difficulty file, their means and the rejections); `test_s1_generate.py` checks the `opponents` field of the generated driving data from invented difficulty files and refuses driving data without it. `test_safe_scrdat.py` uses synthetic DAT/LZW fixtures, including native no-replace races, lock-allocation failures, member-boundary truncation and aggregate limits. `test_s1_generate.py` exercises fixed stage order, pinned sources/dependencies, deterministic receipts, original/recipe changes during conversion, failure isolation and CPU-only HD generation. It also checks the worker's process affinity on invented masks (cores 4-7 when the process may use any of them, otherwise the upper half of its cores or all of 1-2; the same choice in `tools/check_s1_races.py` and `tools/check_shadow_contacts.py`), the mask actually set on the machine running the tests, the v11/v12 recipe contract (v10/v11 differ only by the source hash of `tools/s1_generate.py`, kept and no longer selectable), the v12/v13 recipe contract (v11/v12 differ only by the source hashes of the nine clean-room tools and `tools/s1_generate.py`, kept and no longer selectable), the v13/v14 recipe contract (v12/v13 differ only by the source hashes of the Shadow's identity guards, their readers and callers, and `tools/s1_generate.py`, kept and no longer selectable), the v14/v15 recipe contract (v13/v14 differ only by the source hashes of the ten tools whose comments are in general terms and `tools/s1_generate.py`, kept and no longer selectable) the v15/v16 recipe contract (v14/v15 differ only by the source hashes of the six tools that find the Shadow's remaining per-car values by rule or read them from the user's files and `tools/s1_generate.py`, kept and no longer selectable) and the v16/v17 recipe contract (v15/v16 differ by the source hashes of `tools/repair_shadow.py`, which no longer paints over the bonnet's texture, and `tools/s1_generate.py`, and by the removed `tools/shadow_bonnet_texture.py`, kept and no longer selectable), the v17/v18 recipe contract (v16/v17 differ only by the source hashes of `tools/props3d.py`, `crowd3d.py`, `physics_decode.py` and `tools/s1_generate.py`, kept and no longer selectable) and the v18/v19 recipe contract (v17/v18 differ only by the source hashes of `tools/vegetation3d.py`, `trees.py`, `street_lamps.py`, `crowd3d.py`, `export_track.py` and `tools/s1_generate.py`, kept and no longer selectable). `test_props_rules.py` tests the rules on invented meshes, textures and placements: fences (posts at both ends, rails with gaps, a zigzag of low panels) and what is not one (a banner band, a short panel), a solid structure, a crowd strip on its floor and without one, crossed cards (cactus, lamp post, too wide), a board with its own back plate and one on legs, cut-outs (small, large, lying), the tunnel pieces (lamps under a roof over the road; the same piece far from the road or in the open refused) and their fixtures, the stands (a sloped crowd carpet, not a facade with the same texture; a strip on its floor), and the decoder's per-difficulty rows. `test_plants_rules.py` tests the plant rules on invented sprites and placements: a tree, a palm on a tall trunk and one of thin fronds, a pine and a bush from their silhouettes, and what is not a plant (a cactus, grey, parallel, three-plane, opaque or two-block cards); a forest strip and what is not one (a straight-topped picture, a low, narrow, grey or lying card); snow; the three strip styles from the skyline's peaks; and the street lamps' original lamp posts (a dull-green palm is not one) and stands (touching terraces with their roof, not a short part, a wall far behind or one of another rotation). `test_materials_rules.py` tests the rules that refine the HD pack's material classes on invented textures and usage: how the painted structure runs (straight lines along the axes, irregular texels, repeated dark openings), grey timber, rock and a large rock face, a stone wall with a cut-out top, a building with dark openings and what is not one (fine texels, a small area, a colourful picture), brown panels that are built and brown rock that is not, a painted board and a banner read as a facade, a picture painted in greys, a grey grate and what is not one, an overhead truss, car parts and painted sky left alone, a given class and the class mark, the material indices of an invented `.MLB` and the remaster's own classes named by them, the street lamps' texel density and design classes, and the glass pass's own choices named by material index. The Shadow's identity guards are tested on invented models (`test_repair_shadow.py`, `test_shadow_interior.py`): a car at its model's wheel pivots and the reconstructed car are accepted; another game's `auto00`, wheels moved without the repair's revision or moved inboard, and a missing model are refused. The rules that replaced the Shadow's other per-car values are tested on invented models and texts too: the exporter's arch backing by the body flag (`test_repair_shadow.py`), the windows read from a model's reflection faces and the glazing against them (`test_repair_shadow.py`, `test_shadow_glazing.py`), the bonnet panels over the front tyres, which keep the texture's painted artwork and leave the atlas byte-identical (`test_shadow_bonnet.py`) and the dial's name from an invented `CARDAT.TXT` (`test_shadow_interior.py`). Existing Shadow/launcher/race regressions run alongside them.

A fresh-export regression also removes a welding-collapsed zero-area face before strict glazing classification. It does not relax the verified-window guard; nondegenerate glass outside the windows of the user's model of the car remains rejected. Fresh-shell missing normals are also derived from nondegenerate face winding before strict bonnet validation; invalid geometry is rejected rather than assigned fabricated normals. Existing repaired-asset upgrade paths are unchanged.

## Historical CPU validation

The earlier 2026-12-02 CPU v1 pass completed 152 tests without failures/errors/skips. Two independent original-input builds (about 147 and 149 seconds) produced byte-identical results for all 12 files, including receipts. Native installation/menu/race and all five contact cases pass. A separate guarded renderer check produced `docs/videos/20261202_094642_s1_local_generation.mp4` (15 seconds, 1920x1080, encoded 60 fps); frames at 1/7/13 seconds were inspected. Generation itself used no GPU. Nine protected original/working files remain unchanged after all validation. The exact candidate, initial failures/fixes, hashes and limits are recorded in the execution plan; owner visual approval and actual working-version activation remain pending.


## Per-track HUDs

The HUD converter takes `--track MAP1` through `--track MAP6`.
Use `--per-track` to write the atlas, binary table and manifest as
`MAPn_hud.png`, `MAPn_hud.bin` and `MAPn_hud.json` in the shared
content directory. Track 1 retains the legacy `GAME_hud` stem when
run alone without this option. The race-screen members come from GAME.
The palette and radar walls come from the selected circuit's COL and
MMP files. Original captures at the second red lamp show different
tachometer colours on circuits 1 and 6. The engine resolves the table
from the selected car set, or beside a standalone track. The atlas and
the table are always loaded together.

The reverse stage validates the forward HUD, copies its atlas and radar
geometry and writes `MAPnI_hud.bin`, `MAPnI_hud.png` and `MAPnI_hud.json`.
The table and manifest carry the reverse identity. The worker checks the
new hashes and the shared graphics sources before accepting the layout.
