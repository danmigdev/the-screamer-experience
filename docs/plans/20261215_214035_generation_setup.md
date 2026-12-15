# First-run generation and installation (#11)

## Goal and observation

After a verified source and user-selected toolchain, let the user start local generation,
see real work and a remaining-time estimate, cancel safely, and launch the installed version.
The v0.4.0 setup currently stops at tool selection. The worker produces a validated receipt.
The existing installer stages and activates versions separately and supports rollback.
This is new setup behaviour. Original gameplay rules and command-line races stay unchanged.

## Design

- Keep the native executable as the entry point. Use the private toolchain, explicit quality
  and a verified local source. Preserve generator resource limits and historical recipes.
- Report actual generation and installer milestones to the menu. Isolate work per attempt,
  support cancellation and restart, and protect the previously active version.
- Package only the necessary reviewed project code. Keep all original data, generated files,
  downloaded runtimes and models local.

The existing GPU guard refuses a turn while any `tse.exe` runs. The menu hands off to a
native CPU-only progress companion and closes. The companion waits for that process to exit,
checks the selected source and private tools again and runs the pinned worker in a Windows
job. Its embedded ZIP contains the 43 source-locked scripts and two active recipes. Each
attempt has a private temporary directory. The observer follows committed extractions, stage
logs, image batches and import reports. The installer reports file counts and validates the
new version before a short non-cancellable activation. A failed or cancelled run can start
again. The previous installation remains available for rollback.

## Tests and evidence

The first explicit CPU run cancelled during archive extraction and restarted in the same
window. It completed in about 215 seconds on this host. Track export took about 125 seconds,
HD work 50 seconds and menus 24 seconds. These timings inform the initial estimate and the
weights of the stages. Using the archive extraction speed alone underestimated the duration.
The estimate switches to observed throughput after export. Changes in elapsed time alone
never advance the bar.

The installed launcher accepted the 171-file CPU version. The pinned monitor identified
other GPU applications and refused Real-ESRGAN. That run kept the active pointer byte-identical.
No other applications were stopped. A successful live GPU conversion remains unverified here.
Synthetic tests cover progress through GPU colour, mask and menu image batches.

The [15-second first-run recording](../images/first-run-setup.mp4) condenses a 295-second
run from an empty profile. It shows source verification, the private Python download,
explicit CPU selection, generation and activation. Folder paths are hidden. The original
archives retained their hashes. The installed launcher passed `--install-check` and
19 selector checks. A second generation from the unpacked ZIP activated a new version.
The installed launcher verified that version, rolled back and verified the original version
again. The two manifest hashes exchanged positions and the test profile remained intact.

- Release build, all 11 native suites, both CC0 runs and 871 checks in 16 menu scripts passed.
- All 574 Python tests passed locally. With no game files, 538 passed and 36 skipped.
- The ten-file Windows ZIP passed inventory and checksum checks, all 80 setup and
  installation tests, online tool verification and a 90-frame startup check.
- All 11 headless comparisons matched the local v0.4.0 baseline, including the existing
  nonzero C and D exits. Classic trace SHA-256 excluding wall time was
  `80b8afad63df8367ec17b6cf43257ec44ad8ff4925589e267fb9af314e433485`.
  The finish/replay race log matched byte for byte with SHA-256
  `ae952814005b35958d2eac2f1d6515e0b4ae732c4b3a299f80e3de068a348567`.
