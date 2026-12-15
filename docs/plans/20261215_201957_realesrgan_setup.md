# Managed Real-ESRGAN resources for Windows setup (#10)

## Goal and observation

First-run setup can install the private Python runtime from #98. The current default generation
recipe still requires four files from Upscayl 2.15.0 portable. The generator verifies their exact
identities and stops if they are missing or changed. CPU bicubic is an explicit choice.
This is new setup functionality. It changes no original game rules, assets or historical recipes.
Starting generation and installing the result remain in #11.

## Design

- The [official tag](https://github.com/upscayl/upscayl/tree/4f39acfc6f88260d105920a64deff8431d5e1544/resources)
  supplies all four files individually over HTTPS. They match both the default v24 recipe and the
  corresponding members under `resources/` of [the Windows ZIP](https://github.com/upscayl/upscayl/releases/tag/v2.15.0)
  (archive SHA-256 `6aa2f137ce45bac3877c5634bb0829f398ed757cbf4a72ccdef12b7473407823`).
  Direct downloads take 40,204,309 bytes and skip unrelated models and the desktop app.
- Share the private Python installer's size limits, redirect policy, progress, cancellation,
  exclusive lock and private staging. Check each SHA-256 on receipt and verify the whole file
  list before rename and on reuse. Refuse changed folders without overwriting them.
- Save `menu.generation_quality` after verification or explicit CPU selection. Leave the choice
  unchanged on failure or cancellation. The worker still needs an explicit managed root for
  Real-ESRGAN and no upscaler argument for CPU. Starting the worker belongs to #11.
- Record provenance and licence evidence in the notices. The project distributes no upstream files.

## Tests and evidence

The native test passed with invented missing, altered, truncated, oversized, valid and extra
files. First-run setup downloaded and verified both toolchains under a temporary profile.
The private Python passed `--check-toolchain` with the managed Real-ESRGAN directory.
The test ran no GPU inference or game generation. Inspected setup previews at 1024x768 and 1280x720.

The release build, 11 native suites, both CC0 sample runs and 871 checks across 16 menu scripts
passed. The Python suite passed all 566 tests with local resources. Public settings passed 530
and skipped 36. Tested CPU selection, failed settings writes, cancellation before and during a
download, verified reuse, changed and missing models, concurrent setup and offline recovery
after terminating a live download.

All 11 headless comparisons matched a fresh build of v0.3.0 with the same local build tools,
including the existing C and D exits. Classic trace SHA-256 excluding wall time was
`80b8afad63df8367ec17b6cf43257ec44ad8ff4925589e267fb9af314e433485`. Finish/replay race log
SHA-256 was `ae952814005b35958d2eac2f1d6515e0b4ae732c4b3a299f80e3de068a348567`.
Comparing the published v0.3.0 binary to either local build shows the same small differences
in arcade, default, finish/replay and clocks. They predate this change.

The local Windows ZIP passed its checksum and exact nine-file inventory. The executable contained
all eight download identities. Both CC0 runs and 75 setup and installation tests passed against
the unpacked build. A fresh online menu run passed 13 checks and the private Python validated
the downloaded resources. The packaged menu rendered 90 frames at 1280x720 with DLSS off.
