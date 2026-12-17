# Default Real-ESRGAN generation

## Owner decision

Real-ESRGAN is the default local-generation method. Missing resources, unavailable GPU capacity, altered models, inference errors or invalid output must stop the operation; none permits an automatic switch to bicubic or an old generated pack. CPU bicubic is available only through explicit selection.

Native `tse.exe` remains the user-facing entry point. [First-run setup](INSTALLATION.md#generate-and-install)
closes the rendering engine before the CPU-only progress window starts the generation worker.
The worker retains its GPU checks and stops if another engine or GPU job is active.

## Pinned local backend

The current profile uses the owner's explicitly approved **Upscayl 2.15.0 portable NCNN/Vulkan backend**, with its **upscayl-standard-4x** model. Upscayl's versioned upstream documentation identifies Real-ESRGAN as its underlying technology. This names the exact local backend/model variant; it does not assert that every other Real-ESRGAN model produces identical pixels.

`tools/recipes/s1_tracks_realesrgan_v31.json` locks the SHA-256 identities and sizes of these files.

- `bin/upscayl-bin.exe`
- `bin/vcomp140.dll`
- `models/upscayl-standard-4x.param`
- `models/upscayl-standard-4x.bin`

PE import inspection identified the release OpenMP DLL as the required local dependency. The unused debug `vcomp140d.dll` is not included in the staged allowlist. Vulkan and Windows system libraries remain host prerequisites.

Settings are explicit: model/output scale 4, tile 128, load/process/save threads `1:1:1`, the renderer GPU, PNG compression setting 0, TTA disabled. Outputs record model/backend identities, settings and the monitored device/driver. Reproducibility is measured on the validated host; different drivers/devices must not be assumed bit-identical without testing.

[First-run setup](INSTALLATION.md#real-esrgan-and-cpu-bicubic) downloads these four files on request.
For developer commands, pass the directory printed by `tse.exe --install-realesrgan` to
`--upscaler-dir`. The worker itself still defaults to `work/toolchains/realesrgan` and performs
no search or downloads. Before execution it stages and reverifies only the four inventoried files,
excluding unexpected sibling DLLs and scripts.

## Safety and failure behaviour

- Fresh file/hash checks before inference and after completion; changed resources fail closed.
- The worker keeps an exclusive Windows mutex and refuses concurrent game or upscaler processes. It queries NVIDIA for processes on the selected GPU. For other live contexts outside the recognized desktop list it verifies the executable and samples each engine's cumulative running time over 750 ms using [Windows performance counters](https://learn.microsoft.com/en-us/windows/win32/api/pdh/nf-pdh-pdhgetrawcounterarrayw). An idle context can remain open. Activity on any engine of that adapter, an inaccessible process or incomplete measurements stop the attempt. Only confirmed stale entries are ignored. This is a check at session start. Memory, temperature and power monitoring continue during inference.
- One explicitly approved RustDesk desktop context is recognized by exact canonical installed path and SHA256, after its PURSLANE signature was verified locally. This is not a basename-wide exception: another location or updated binary remains blocked. Its resource usage still counts toward every GPU/RAM/power limit; other compute jobs remain excluded.
- Limits: VRAM at most 10,000 MiB, temperature at most 82 C, at least 8 GiB free RAM, and no power draw above 185 W sustained for 15 seconds. High power already present at job start blocks launch.
- One inference process at a time, bounded tile/threads and timeout, BelowNormal priority and inherited CPU affinity F0 (on a machine with 4 or fewer logical cores, the upper half of the cores the worker may use; see [local generation](LOCAL_GENERATION.md)).
- A native Windows kill-on-close job owns the launched upscaler and descendants, including when its parent is interrupted. Failure to establish ownership stops the child rather than running unmonitored.
- Expected PNG filenames and exact 4x dimensions are checked; missing, additional, linked or corrupt images fail validation.
- A failed job retains diagnostic staging but cannot publish a successful native content receipt. No automatic retry with a different algorithm, cache or model.

### Selecting a GPU

The engine passes its Direct3D adapter's eight-byte Windows LUID to setup. The worker
queries [Vulkan device IDs](https://docs.vulkan.org/refpages/latest/refpages/source/VkPhysicalDeviceIDProperties.html)
and matches the LUID. It then uses the device UUID to query the same GPU through
[NVIDIA SMI](https://docs.nvidia.com/deploy/nvidia-smi/index.html). The private IDs
are excluded from the receipts.

Upscayl 2.15 reports its own numbered devices before rejecting an out-of-range index.
Setup uses that inventory without processing an image. It requires a unique name match
to the selected Vulkan adapter and passes the resulting index to `-g`. Each GPU stage
checks the selection again and verifies the backend log. Progress and output metadata
show the selected device. The device index may differ from the engine's `--adapter` number.

This monitoring profile requires NVIDIA on Windows. An ambiguous device, missing
measurements or a changed GPU inventory stops the job. Choose CPU bicubic explicitly
to generate without GPU inference. Running the worker directly without an engine LUID
requires exactly one eligible NVIDIA adapter.

## Recipe selection

The default `s1-tracks-shadow-realesrgan-v31` recipe pins the renderer selection
policy, adapter lookup and activity checks. See the [recipe hashes and archive
list](LOCAL_GENERATION.md#fixed-original-input-recipe) for both quality options.

The worker checks for completed inference on the same backend in the HD and
HUD stages for each forward circuit and in the shared front-end stage.
Two layout jobs can run together, with one GPU stage at a time. The
[reverse layouts](LOCAL_GENERATION.md#reverse-layouts) share their forward
circuit's HD textures and use the validated HUD art without a second inference.

Recipe history (v24 was v23 with only the pinned source hashes of the cockpit tools, in which the materials take their colours and texture samples from regions measured on the user's own cockpit picture instead of sample boxes written in per-car tables and whose per-car comments describe the pictures without their painted texts (`tools/cockpit3d.py`, `dash3d.py`), and of `tools/s1_generate.py`, whose defaults point at it: every generated file is byte-identical; v23 was v22 with only the pinned source hashes of the tools that name the remaster's own material classes by their index in the track's `.MLB` instead of their texel address and size (`tools/hd_materials.py`; `hd_textures.py`, which the generation now gives the track's `.MLB`; `street_lamps.py`, `surfaces.py`, `terrain_blend.py` and `export_track.py`, which pass it on), and of `tools/s1_generate.py`, whose defaults point at it: every generated file is byte-identical; v22 was v21 with only the pinned source hashes of the cockpit tools, which measure the dash's shape in the cockpit picture (round 2's instrument cluster outline, the lip, the material bands, the canopy) on the user's own cockpit picture instead of reading per-car tables written in the code (`tools/cockpit3d.py`, `dash3d.py`), and of `tools/s1_generate.py`, whose defaults point at it: every generated file is byte-identical; v21 was v20 with only the pinned source hashes of the cockpit tools, which measure round 1's binnacle (the instrument hood as a rounded rectangle, used only by `tools/cockpit3d.py --round1`) on the user's own cockpit picture instead of reading per-car tables written in the code (`tools/cockpit3d.py`, `dash3d.py`), and of `tools/s1_generate.py`, whose defaults point at it: every generated file is byte-identical; v20 was v19 with only the pinned source hashes of the tools that refine the HD pack's material classes by rules on the materials' texels and usage instead of a part of the per-material table (`tools/hd_materials.py`, and its users `street_lamps.py`, which measures the texel density, and `surfaces.py`; `hd_textures.py`'s description of info bit 13), and of `tools/s1_generate.py`, whose defaults point at it: every generated file is byte-identical; v19 was v18 with only the pinned source hashes of the cockpit tools, which measure each gauge on the user's own cockpit picture instead of reading per-car tables written in the code and whose note on the Shadow's camera names no real car (`tools/cockpit3d.py`, `dash3d.py`), and of `tools/s1_generate.py`, whose defaults point at it: `MAP1_cockpit.bin` is byte-identical and `MAP1_cockpit.json` differs only by that note; v18 was v17 with only the pinned source hashes of the tools that recognise the plants (their kind, their snow and the style of a forest strip), the original lamp posts and the stands the street lamps keep clear of or light by rules on their shape, texels and placement instead of tables or parts of their names (`tools/vegetation3d.py`, `trees.py`, `street_lamps.py`, `crowd3d.py`, `export_track.py`), and of `tools/s1_generate.py`, whose defaults point at it: every generated file is byte-identical; v17 was v16 with only the pinned source hashes of the tools that recognise the track's see-through objects, stands and tunnel pieces by rules on their shape, texels and placement instead of tables of their names (`tools/props3d.py`, `crowd3d.py`), of the physics decoder, which labels its per-difficulty rows by the difficulty file's letter or their position (`tools/physics_decode.py`), and of `tools/s1_generate.py`, whose defaults point at it: every generated file is byte-identical; v16 was v15 with the Shadow's bonnet texture kept as the original paints it: `tools/repair_shadow.py` no longer paints over the vent painted on the bonnet's texture and `tools/shadow_bonnet_texture.py` is removed and no longer pinned, so the bonnet's texels in `MAP1.scrm` and in the HD image upscaled from them are the original's, and the cockpit's paint, accent and driver-suit colours, sampled from the car's texture, move by one or two units per channel; the pinned source hash of `tools/s1_generate.py` changes with its defaults; every other generated file is byte-identical; v15 was v14 with only the pinned source hashes of six tools changed, in which the Shadow's remaining per-car values are found by rules or read from the user's files instead of written in the code (the wheel-arch backing by its model's body flag, the windows from its own model's reflection faces, the bonnet panels over its own front tyres, the name on its dials from `LOCAL/CARDAT.TXT`) (`tools/cockpit3d.py`, `export_track.py`, `repair_shadow.py`, `shadow_bonnet.py`, `shadow_glazing.py`, `shadow_interior.py`), and of `tools/s1_generate.py`, whose defaults point at it: every generated file is byte-identical; v14 was v13 with only the pinned source hashes of ten tools changed, whose comments and docstrings describe the original's content in general terms, without values or names from the game's data files (`tools/crowd3d.py`, `export_track.py`, `flipbook.py`, `ground_fill.py`, `physics_decode.py`, `props3d.py`, `scrtrack.py`, `street_lamps.py`, `vegetation3d.py`, `waterfalls.py`), and of `tools/s1_generate.py`, whose defaults point at it: every generated file is byte-identical; v13 was v12 with only the pinned source hashes of the Shadow's identity guards changed, which compare the car's wheels with the wheel pivots of its own model in the user's extraction instead of numbers written in the code (`tools/repair_shadow.py`, `shadow_interior.py`, `scr3d.py`, `export_track.py`, `cockpit3d.py`), and of `tools/s1_generate.py`, whose defaults point at it: every generated file is byte-identical; v12 was v11 with only the pinned source hashes of nine tools changed, whose comments and docstrings no longer name addresses or routines of the original executables, and of `tools/s1_generate.py`, whose defaults point at it: every generated file is byte-identical; v11 was v10 with only the pinned source hash of `tools/s1_generate.py` changed: its process affinity fits machines with 4 or fewer logical cores, and every generated file is byte-identical; v10 was v9 plus the race screen's HUD art stage `tools/hud_assets.py`, S1-072 increment 5b, through its own guarded inference with the same backend, model and settings; v9 was v8 plus the explicit race-screen art of the front-end stage, S1-072 increment 5a: the race screen's big font and its start lights of `GFX/GAME.DAT` join the pack, the lights through the same guarded inference as the other sprites; v8 was v7 plus the explicit letter-mark method of the front-end stage, S1-072 increment 3b: the letter cube's isolated small marks by `scale4x` over the network's blank cube, see [local generation](LOCAL_GENERATION.md); v7 was v6 plus the camera-post stage, S1-072 increment 2, which runs no inference; v6 was v5 plus the five front-end archives and the front-end stage, S1-072 increment 0; v5 was v4 plus `DATA/GEN.DAT` and the classic driving data stage; the MAP1 HD stage and its lock are unchanged). The front-end stage (`tools/s1_frontend.py`) runs its own guarded inference job with the same pinned backend, model and settings: the 2D atlas, the 19 pictures and the menu object textures in one call, colour and coverage upscaled separately. Its fonts use the explicit pixel-art method `scale4x-shades` in both recipes, a visible per-asset choice recorded in the pack manifest and explained in [local generation](LOCAL_GENERATION.md#original-front-end-s1-072-increment-0). The CPU recipe uses bicubic for the rest.

### Developer commands

Use the pinned numerical environment and reviewed resources.

```text
python -I -B tools/s1_generate.py --check-toolchain --upscaler-dir REVIEWED_RESOURCES
python -I -B tools/s1_generate.py --originals ORIGINAL_INSTALLATION --out NEW_CONTENT_DIRECTORY --upscaler-dir REVIEWED_RESOURCES
```

To select CPU bicubic explicitly, run the following command.

```text
python -I -B tools/s1_generate.py --quality cpu --originals ORIGINAL_INSTALLATION --out NEW_CONTENT_DIRECTORY
```

That selects the `s1-tracks-shadow-cpu-v32` source lock. Earlier CPU and
Real-ESRGAN recipes retain their original hashes and require matching
historical sources. Both current profiles omit optional SURF emission
and ambient physics-table lookup.

The worker passes its selected recipe explicitly to every stage. Real-ESRGAN completion requires actual guarded inference, matching HD metadata (`base: realesrgan`) and the exact verified upscaler provenance. A CPU-labelled output cannot be relabelled and published as the default result.

## Recorded bounded validation

These measurements cover an earlier single-circuit recipe.

The 2026-12-02 pass completed 173 tests with zero failures/errors/skips. Two independent default builds took about 171 seconds each and produced identical bytes for all 12 output files. Four real inference jobs (colour and coverage for each build) passed; backend logs confirm Vulkan device 0 is the monitored NVIDIA RTX 4070, with driver 616.92 on this host.

Observed inference peaks were 3153 MiB VRAM, 63 C and 158.7 W, with at least about 35.75 GiB free RAM in the sampled records. Native staging, installed-root checks/menu, a complete race and all five contact scenarios passed. A guarded 15-second 1920x1080 encoded-60-fps clip was inspected at 1/7/13 seconds: `docs/videos/20261202_112823_s1_realesrgan.mp4`. This is not a real-time performance certificate or owner visual approval.

Originals, working-version files, the approved resources and the historical CPU v1 recipe remain unchanged. No working-version activation or publication occurred. Detailed identities, preserved first-attempt failures and remaining limits are in the execution plan.

## Distribution and provenance limits

The owner approved executing this particular existing package, including private staged copies, for local testing. That is not approval to upload or redistribute the binary, model or generated game assets.

Upstream references consulted:

- `https://raw.githubusercontent.com/upscayl/upscayl/v2.15.0/README.md` identifies Real-ESRGAN and links the backend, described there as AGPLv3.
- `https://github.com/upscayl/upscayl-ncnn` is the linked backend source project.

The local package's hashes establish which bytes were used, not publisher authentication or a complete model/dependency licence audit. Corresponding source/notices, exact weight provenance and redistribution terms still require review before bundling a public installer. No tool/model bytes belong in source commits in this task.

Original game files and all enhanced outputs remain local. See [distribution policy](DISTRIBUTION_POLICY.md), [safe generation](LOCAL_GENERATION.md) and the [execution plan](plans/20261202_100401_realesrgan_default.md) for results, failures and remaining acceptance gates.
