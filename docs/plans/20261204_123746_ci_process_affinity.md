# CI fix: a process affinity that fits the machine

Created 2026-12-04 12:37:46. Branch `fix/process-affinity` from `main` (`e2a9ef2`), worktree `wt/fix-process-affinity`.
Evidence, scripts and logs: `sc/work/agent_ci_fix/20261204/` (local only). Nothing is pushed by this work.

## Problem

The first run of the test pipeline (`.github/workflows/tests.yml`) failed with 41 errors: every test that runs the
local generation stopped at `tools/s1_generate.py` `constrain_process()`, which asked Windows for the fixed affinity
0xF0 (logical cores 4-7). The `windows-2022` runner has 4 logical cores, so the mask names no core of the machine and
`SetProcessAffinityMask` fails with `WinError 87`. A contributor with 4 or fewer cores would see the same. The same
fixed mask is in `tools/check_s1_races.py` and `tools/check_shadow_contacts.py`.

## Rules

- On the owner's 16-thread machine the affinity stays exactly 0xF0 and the priority BelowNormal.
- `s1_generate.py` is pinned by source hash in the recipes: a source change gets new recipe revisions (Real-ESRGAN v11,
  CPU v12) that differ from v10 / CPU v11 only in the pinned hashes of the changed sources; v10 / CPU v11 stay byte-
  unchanged, historical and no longer selectable. The generated payload must stay byte-identical.
- GPU jobs one at a time behind the gate in `tools/s1_upscaler.py`. CPU work BelowNormal, affinity 0xF0, `/MP4`, at most 4
  threads.

## Steps

- [x] 1. Pure mask choice `affinity_mask(available, preferred=0xF0)`, from the process's current affinity mask (always a
      subset of the system's): the preferred cores the process may use; if none, the upper half of the available cores, or
      all of them when only 1-2 are available. Same logic in the two check tools. Measured on the owner's machine: a
      process started with `start /affinity F` still reports the system mask 0xFFFF, so only the process mask shows the
      limit; a mask outside the system mask reproduces `WinError 87`; inside a job object with an affinity limit Windows
      accepts any in-system mask and keeps the job's cores.
- [x] 2. Unit tests with invented masks (32, 16, 8, 6, 5, 4, 3, 2, 1 cores, sparse masks), the three copies agree; the mask
      actually set on the machine running the tests (a job's cores tolerated).
- [x] 3. Recipes Real-ESRGAN v11 / CPU v12 (`pin_ci_fix_recipes.py` in the evidence folder: only `s1_generate.py`'s hash
      changes), defaults, tests and documents.
- [x] 4. Pipeline actions on Node 24 majors: `actions/checkout@v7` (v7.0.1) and `actions/setup-python@v7` (v7.1.0), both
      `runs.using: node24` at their `v7` tags.
- [x] 5. Build (`build.bat release`, own `BUILD_NAME`), the 8 native tests, `tools/run_ci_tests.py` normally and with the
      process limited to cores 0-3.
- [ ] 6. Payload proof: CPU v12 done (byte-identical to increment 5b's `gen_v11cpub`); Real-ESRGAN v11 against `gen_v10b`
      pending, the GPU gate was closed for 45 minutes by another project's job.
- [x] 7. Signed-off commit on the branch.

## Results

- Recipes: `s1_map1_realesrgan_v11.json` `07a7c202009f6cb0db2ca911212646aa78a12f78d0cff21d1a83438ecc27c726`,
  `s1_map1_cpu_v12.json` `362a65c55a6971a0933d8fb2d5b2322b6cf1ff7758e4a941f19cf9ad6f763c39`; `tools/s1_generate.py`
  `1bb5bcdc...` -> `8b6e2f66...`, the only changed hash of the 44 pinned sources. v10 (`c0048720...`) and CPU v11
  (`6121f400...`) byte-unchanged.
- Affinity probe of `constrain_process()` (owner's machine, system mask 0xFFFF): full mask -> 0xF0; `start /affinity F`
  -> 0xC; `3` -> 0x3; `1` -> 0x1; `F00` -> 0xC00. The old code set 0xF0 in every case (outside the process's limit).
- Build `build.bat release` (`BUILD_NAME=ci_fix`): OK. Native tests: 8 of 8 pass (328, 41, 107, 67, 339, 62, 2762, 893
  checks, 0 failed).
- `tools/run_ci_tests.py`: normal 411 tests, 0 failures, 0 errors, 34 skipped; limited to cores 0-3 (`start /affinity F`)
  411 tests, 0 failures, 0 errors, 34 skipped.
- CPU v12 generation: 167 payload files byte-identical to increment 5b's `gen_v11cpub`, none added or missing; the receipts
  differ only by the recipe (id, version, SHA256) and `s1_generate.py`'s hash; process mask 0xFFFF -> 0xF0; originals
  unchanged.
- Real-ESRGAN v11 generation: pending. Attempt 1 passed the gate at 12:55; its export stage (MAP1.scrm, the lights, the
  lamps and the vegetation statistics) is byte-identical to `gen_v10b`, then the HD stage's own GPU check refused to
  overlap another project's GPU job, so nothing was published (failure retained). Attempt 2 waited at the gate (60 s
  polls) from 12:57 to 13:44, blocked by the same job, and stopped after 45 minutes. To run when the GPU is free:
  `wait_gpu.py -- python -I -B generate_ci_fix.py gen_v11c` in the evidence folder.
