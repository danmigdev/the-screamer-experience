# Screamer (1995) port - hardware renderer with DLSS

Created: 2026-11-28 20:36
Status: Phase 1 done (renderer + DLSS verified on RTX 4070); Phase 2 next

## Goal

Port Screamer (Graffiti / Virgin Interactive, 1995, DOS) to a modern Windows engine
with a GPU renderer (Direct3D 12) and NVIDIA DLSS integrated through Streamline.
Primary target hardware: GeForce RTX 4070 (laptop, hybrid with AMD iGPU).

The port is a new engine that loads the original data files from a user-provided
installation. Game data is never redistributed with the port.

## Context (as found on 2026-11-28)

### Original game package (`game/`, extracted from `Screamer_1995.zip`)

- `SCREAMER/STARTH.EXE`, `STARTL.EXE`: MZ stub + LE (DOS/4GW linear executable), 32-bit
  protected mode. H/L = high/low detail builds (sizes differ by 4 bytes, ~405k bytes differ).
- `SCREAMER/DOS4GW.EXE`, `HMI*.386` (HMI sound drivers), `SETUP.EXE`.
- `SCREAMER/DATA/MAP1..6.DAT`: high-entropy, probably compressed track data.
- `SCREAMER/DATA/MAP1I..6I.DAT`: uncompressed, little-endian int32 records (likely
  track/AI metadata).
- `SCREAMER/GFX/MAP1..6{H,L}.DAT`: per-track graphics, high/low detail, compressed.
- `SCREAMER/GFX/GRAF.DAT`: image directory, header references 320x200 (0x140 x 0xC8).
- `SCREAMER/GFX/MENU.DAT`: starts with a 6-bit VGA palette (values 0..0x3F).
- `SCREAMER/GFX/GAME.DAT`, `DATA/GEN.DAT`: compressed.
- `SCREAMER/DATA/SOUND.DAT`: raw unsigned 8-bit PCM. `DATA/MUSIC.DAT`: HMI/AdLib.
- `SCREAMER/TABS/PERSP01.TAB`, `VIS.TAB`: precomputed perspective / visibility tables.
- `cd/Screamer.cue/.bin`: track 1 data, tracks 2-8 CD audio (in-game music).

### Toolchain on this machine

- Visual Studio 2019 Build Tools (MSVC 14.29), Windows SDK 10.0.19041 (dxc, fxc).
- No CMake, no Ninja: build is driven by `build.bat` (cl + dxc).
- GPUs: NVIDIA GeForce RTX 4070 (driver 32.0.16.1692) + AMD Radeon iGPU.

### Streamline / DLSS

- Streamline SDK 2.14.16 (2026-10-16) in `third_party/streamline`
  (fetched by `tools/fetch_streamline.ps1`).
- RTX 4070 supports: DLSS Super Resolution, DLAA, Frame Generation (2x), Reflex.
  Not supported: Multi Frame Generation (RTX 50 only), DLSS 5 (NVIDIA states RTX 50).
- SL 2.14.16 already defines `kFeatureDLSS_NR` (1004) and the "uplift" buffer tags
  (`kBufferTypeUpliftInputColor/OutputColor/ControlMask`), but ships no header or plugin
  for them. These look like the DLSS 5 entry points; integrate once a plugin is public.

## Architecture decisions

- Direct3D 12, C++17, DirectXMath (row-vector, row-major: same convention as Streamline).
- Streamline in manual-hooking mode, `sl.interposer.dll` loaded dynamically after an
  NVIDIA signature check. If anything fails, the app keeps running without DLSS.
  - `slSetD3DDevice` is called right after `D3D12CreateDevice`, before any hooked call.
  - Device and DXGI factory are upgraded with `slUpgradeInterface`; the command queue and
    swap chain are created through the proxies, so Present reaches `presentCommon()`.
    All other calls use native interfaces.
  - Teardown order: `slShutdown` -> release device/swap chain/proxies -> `FreeLibrary`
    (the proxy code lives in `sl.interposer.dll`; unloading earlier crashes on release).
  - OTA updates disabled (offline, reproducible). Engine type `eCustom` + project GUID.
- Adapter: highest-performance hardware adapter, preferring NVIDIA (hybrid laptops);
  `NvOptimusEnablement` / `AmdPowerXpressRequestHighPerformance` exported.
- Reversed-Z depth (D32_FLOAT, clear 0, GREATER), `depthInverted = true`.
- Motion vectors: R16G16_FLOAT, UV units, `prevUV - curUV`, computed from un-jittered
  clip positions, `mvecScale = {1,1}`, camera motion included.
- Jitter: Halton(2,3) in pixels, phase count `8 * (display/render)^2`, applied in clip
  space in the vertex shader as `x += 2*jx/W, y -= 2*jy/H`; the same `(jx, jy)` is passed
  as `Constants::jitterOffset`. Verified (see Phase 1 results). F4 / `--flip-jitter` negate it.
- Render-resolution targets: color R16G16B16A16_FLOAT, motion, depth. DLSS output is a
  display-resolution R16G16B16A16_FLOAT UAV; a final blit pass writes the swap chain.
- HUD/menus (later) are drawn after upscaling at display resolution.
- Sky drawn as a full-screen pass with correct (rotation-only) motion vectors.

## Phases

### Phase 1 - Renderer foundation (done)

- [x] Fetch Streamline SDK, inspect API (2.14.16).
- [x] Inspect game package, catalog files.
- [x] `build.bat` (cl + dxc, copies Streamline DLLs next to the exe). Builds clean at /W4.
- [x] D3D12 device, swap chain, frame pacing, adapter selection (RTX 4070 picked over iGPU).
- [x] Scene pass: color + motion vectors + depth, jitter, sky.
- [x] Procedural test scene: looping track, thin poles (AA stress), moving cars, chase cam.
- [x] Streamline integration: init, support check, optimal settings, tags, constants,
      evaluate; mode switching; fallback path.
- [x] Final blit with debug views (color / motion vectors / depth).
- [x] Headless verification: `--frames N --screenshot file.png`.
- [x] Verify on RTX 4070: no warnings/errors in the SL log in any mode.

Results (2026-11-28, RTX 4070, driver 616.92, NGX DLSS 310.9.16, 1600x900 output):

| Check | Result |
|---|---|
| DLAA | render 1600x900 -> 1600x900 |
| DLSS Performance | render 800x450 -> 1600x900 |
| Jitter sign, Performance vs DLAA reference (MAE, static scene) | +: 0.451, flipped: 1.166, native no-AA: 0.658 |
| Motion vectors, paused static scene | 0.0% pixels moving (no spurious motion, sky included) |
| Motion vectors, chase camera | 96.6% pixels moving, chased car neutral, radial flow on road |
| Exit / shutdown | exit code 0 in all runs |

Known gaps (acceptable for phase 1):
- Test geometry lives in an upload heap; real track data should go to a default heap.
- No exposure texture (LDR content, `colorBuffersHDR = false`).
- No HUD/UI pass yet; it will be drawn after DLSS at display resolution.

### Phase 2 - Data formats (reverse engineering)

- Identify the compression used by `MAP*.DAT`, `GAME.DAT`, `GEN.DAT` (look for the
  decompressor in the LE executable).
- Palette(s), textures and sprites (`GRAF.DAT`, `MENU.DAT`, `MAPxH.DAT`).
- Track geometry and object placement (`MAPx.DAT`, `MAPxI.DAT`), `VIS.TAB`.
- Car models.
- Tooling: an LE loader for Ghidra (or convert LE to a flat image) to disassemble
  `STARTH.EXE`; small Python extractors under `tools/`.
- Deliverable: track/car viewer inside the new renderer.

### Phase 3 - Gameplay

- Physics, AI, race rules, timing, replays, from the executable.
- Input (keyboard, XInput).

### Phase 4 - Audio, front end, HUD

- CD audio tracks 2-8, `SOUND.DAT` PCM effects, menus, HUD at display resolution.

### Phase 5 - NVIDIA extras

- DLSS Frame Generation (needs swap chain proxy via `slUpgradeInterface`) and Reflex.
- DLSS 5 (`kFeatureDLSS_NR`) when Streamline ships the plugin (RTX 50 hardware).

## Risks and open questions

- Compression format of the `.DAT` files is unknown; may need decompressor RE first.
- No CMake on the machine; if the project grows, install CMake or add a `.vcxproj`.
- Production DLSS requires an NVIDIA application ID; development uses engine type
  `eCustom` + project GUID.
- The VS 2019 Build Tools instance is flagged incomplete by the installer; `build.bat`
  uses `vswhere -all` to find it anyway.

## Progress log

- 2026-11-28: plan created; Streamline 2.14.16 downloaded; game package extracted and
  catalogued.
- 2026-11-28: phase 1 implemented and verified on the RTX 4070 (see results table).
  Fixed during verification: `presentCommon()` not observed (needed proxies via
  `slUpgradeInterface`), hooks used before `slSetD3DDevice`, crash at exit from unloading
  `sl.interposer.dll` before the proxies were released.
