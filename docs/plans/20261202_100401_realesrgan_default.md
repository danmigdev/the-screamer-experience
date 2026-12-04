# Real-ESRGAN default generation

Created 2026-12-02 10:04:01. Owner explicitly selected Real-ESRGAN as the default. CPU bicubic is explicit opt-in only, never automatic fallback.

## Boundaries

One TSE product, native tse.exe entry point. Preserve originals, working installation, historical CPU evidence and pending changes on feat/local-install-updates. No commits, uploads, downloads or working-version activation. Local execution approval does not grant redistribution rights.

## Steps

1. [x] Identify the existing backend/model, pin required files and inspect invocation/provenance.
2. [x] Implement the default versioned Real-ESRGAN recipe, explicit CPU alternative, guarded process ownership and no-fallback tests.
3. [x] Run regressions and two independent guarded original-input builds; compare every output byte on this host.
4. [x] Validate native staging/menu/race/contacts and inspect a guarded 15-second clip without replacing the working version.
5. [x] Finish documentation/board update and stop the observer. S1-039 remains In Progress / partial / candidate at Kanban revision 50; all other cards are unchanged. The observer stopped successfully and scoped diff checks pass. Broader S1-039/M1/release acceptance remains open.

## Approval, backend and licensing scope

- The permission classifier initially blocked the downloaded executable. The owner explicitly approved this exact Upscayl 2.15.0 executable/model, including private staged copies, through the permission question. No workaround was used; resource monitoring was paused until approval.
- Help inspection from a private copy confirms NCNN/Vulkan model/scale/tile/GPU/thread options. Its unsigned -1 usage exit was recorded; this was help, not inference.
- PE imports identify vcomp140.dll as the only local OpenMP dependency. The unused debug vcomp140d.dll is excluded from the staged/recipe allowlist.
- The pinned set is upscayl-bin.exe, vcomp140.dll, upscayl-standard-4x.param and .bin, with exact SHA256/size identities. Model/binary bytes remain ignored local files, not source content.
- Upstream Upscayl v2.15.0 README identifies Real-ESRGAN and links the upscayl-ncnn backend as AGPLv3. This is not publisher authentication or a complete licence clearance for exact weights, executable and dependencies. Redistribution/corresponding-source/notices review remains required.

## Implementation

- Default: `s1-map1-shadow-realesrgan-v1`; model/output scale 4, tile 128, load/process/save threads 1:1:1, GPU 0, PNG compression setting 0, no TTA.
- `s1_generate.py` defaults to this recipe, passes it explicitly to all stages and requires real inference plus matching HD/backend/model provenance. Default managed resources are explicit, not discovered opportunistically in Downloads.
- `s1_upscaler.py` verifies/stages only the four allowlisted files, reserves a cooperative GPU slot, checks other work and fresh resources, and owns inference children with a Windows kill-on-close job. Changed/missing files, HOLD, timeout, invalid/missing/linked/wrong-sized images or nonzero exit fail closed.
- GPU/RAM gates: 10000 MiB VRAM, 82 C, 8 GiB minimum free RAM, and 185 W sustained for 15 s. High power already present at job start blocks launch. No process belonging to another task is stopped.
- Unknown live/inaccessible GPU PIDs block. Only positively confirmed exited/nonexistent PIDs are ignored as stale. Normal observed WDDM desktop contexts remain distinguished from dedicated work.
- `--quality cpu` explicitly selects new CPU v2. Historical CPU v1 recipe/evidence remains byte-identical and is not silently repinned to new source. Missing GPU support does not select CPU.
- The native installer consumes the generated content receipt unchanged. Managed runtime/model provisioning and native setup UI remain future integration, not something users must implement with scripts.

## Preserved failures and corrections

- First synthetic run: 171 tests, one fixture assertion failed because Windows returned the canonical long path rather than its short alias. The test now compares resolved paths; production checks were not weakened.
- First real attempt stopped at the exclusive GPU queue check before inference. Protected files remained unchanged. The unidentified blocking context was not captured by the original generic message; a later scan was clear. Added PID diagnostics, a preflight before expensive export and tests for safely handling positively exited PIDs. No whitelist expansion or resource-threshold weakening was used.
- A bounded read-only test-gap agent supplied four extra cases for mid-inference HOLD, failed child ownership, linked output and wrong-sized output. No commands, tests or binaries were run by that agent.

## Final measured results

- **173 tests PASS**, 0 failures/errors/skips. Includes actual Windows job-object cleanup of an owned synthetic Python child, not actual GPU inference in the unit suite.
- Two independent original-input Real-ESRGAN builds: **171.468 s** and **171.563 s**. All **12 output files** are byte-identical, including receipts.
- Four real inference jobs (colour and coverage per build) PASS with complete 4x outputs. Backend logs confirm **Vulkan device 0 = NVIDIA GeForce RTX 4070**, matching the monitored GPU; the integrated AMD adapter is listed as device 1. Driver recorded: 616.92. This is host-specific mapping evidence, not universal hardware acceptance.
- Observed inference peaks: **3153 MiB VRAM**, **63 C**, **158.7 W**; minimum sampled free RAM about **35.75 GiB**. All configured gates passed.
- Recipe SHA256: `c35a71122e4275569dabc21bd3e843648106d6f4bd1b10efe542bfa546590ac8`.
- Native content receipt SHA256: `be4275a2863bd497ac18afe0e903c586ae38e06676a7005f254a811ff1e984c5`.
- Real-ESRGAN HD atlas SHA256: `56879c651b08c95351feb3f7fcf955758150a4641daa3612ecf3f470b49a77bd`.
- SCRM/cockpit geometry remains identical to the validated fresh original-input recipe; the HD image/derived masks and provenance change as intended.
- Native staging, isolated activation, installed-root integrity/menu, complete headless race and all five race/rear/wall/T-bone/side contact cases PASS.
- Video: `docs/videos/20261202_112823_s1_realesrgan.mp4`, H.264, 1920x1080, encoded 60 fps, 900 frames, exactly 15 seconds. Frames at 1/7/13 s inspected: visible road/glazing, textured scenery, coherent cockpit/HUD, changing mirror scene and steering/instruments; no blank capture. Not owner aesthetic approval, all-view coverage or a real-time performance certificate.
- The 14-file generation preservation set passed; post-render checks also verify original Downloads resources against the selected hashes. Original archives, working runtime/assets/manifest, approved resources and historical CPU v1 remain unchanged. No working-version promotion, commit or upload.

## Evidence

Base: `work/agent_realesrgan/20261202_100401/`.

- `backend_inventory.json`, `backend_help.txt`, `pe_imports.json`: exact local backend identification and required DLLs.
- `tests1/`, `tests2/`, `tests3/`: preserved initial assertion, 171-pass intermediate and 173-pass final suite.
- `attempt1/`: pre-inference queue refusal; no completed output.
- `attempt2/results.json`: independent build timings, identities, output comparison and preservation.
- `attempt2/.build*.generate-*/logs/upscale_*.json` and `.log`: actual inference commands, resource samples, results and adapter logs.
- `attempt2/acceptance/results.json`: native/renderer checks, commands and video metadata.
- `attempt2/verification.json`: final inspected result, provenance and post-render preservation checks.
- `recipe_history/`: development lock versions retained; CPU v1 source file itself is unchanged.

## Remaining gates

Package/provision the reviewed conversion runtime and exact resources behind native setup; complete binary/model licence and provenance review before public redistribution; broaden supported input/track and hardware profiles; obtain owner visual acceptance and S1-005 activation approval. CPU is only an explicit alternative. Frozen projects and S1-062/S1-064 remain untouched.
