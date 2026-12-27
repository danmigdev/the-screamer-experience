# #351 | Preserve profiles across repair and upgrades

## Goal and current behaviour

The existing versioned [profile slots](../LOCAL_PROFILES.md) isolate
explicit game and player choices. Previous tests checked legacy files
and recovery separately. A camera override can mask an invalid stored
value. A failed replacement can affect an earlier backup. Upgrade
checks need to include neighbouring slots and their backups.

## Design

Keep verified legacy bytes and unrelated settings, records and career
files intact. Validate the existing slot before changing it, preserve
the last known good data on failure and make recovery explicit.
Scope persisted values to their eligible entries. Avoid inferring
qualification or reward rules that belong to #365.

The existing S1 serializers and default-folder rename are separate from
optional slots. There is no older supported S2 schema to convert. Keep
version 1 and its compact encoding. Before changing an owned slot, copy
its validated bytes to its own previous file. If the primary cannot be
replaced, restore the former backup. Reject incompatible controls,
cameras and progress before modifying the document.

The caller supplies stable eligible IDs. A local session checks its
layout and vehicle against the content index and may change its camera
only. Other entries can hold a boolean unlock, a stable difficulty ID
and an integer record value. The ID must distinguish event, layout,
record category and every other rule that changes eligibility. Those
values are a storage contract, with no new awards or standings logic.

## Verification

Use synthetic legacy, new, malformed and incompatible profiles. Check
unrelated hashes before and after repair and rollback, failure to
replace a primary, eligibility changes and switching games and slots.
Exercise the native profile tests, the upgrade checks and an isolated
application session. Keep all private inputs and profiles untracked.

## Results

- Windows x64, MSVC C++17, `build.bat release` succeeded. The engine
  SHA-256 was `1196a0d0749eaa1c97e402b39d16068400aa5d337064a9aba032dc6209761212`.
  Two runs of the release trace check matched the reference
  `337e023d14f31f9689b0ec166ab2d47d0fcc0e3f9b60ac5cbdcda2f69e992d48`.
- `tools/test_engine_units.bat` passed all 27 executables. The storage
  tests checked the real S1 settings, career and record serializers,
  active and absent entry IDs, stale writers, incompatible versions,
  missing and truncated files and explicit recovery. A read-only
  primary, blocked backup and a handle denying replacement all reported
  failure. The original bytes and previous recovery point survived.
  The command tests rejected invalid saved controls and an incompatible
  camera even when a new value or another vehicle was selected.
- The private package check exercised a clean candidate, previous
  release, upgrade, rollback and reactivation with twelve CPU layouts
  from recipe v107. All twelve files under the disposable profiles
  directory kept their hashes, including seven legacy files, three
  explicit slots, a previous copy and the retained damaged bytes.
  The synthetic installer integration test also exercised the candidate
  executable with invented index entries and no original game files.
- The separate `build.bat release s2setup` engine had SHA-256
  `2402f14f189c80c8fce3969e881e6e607ee1f2c0f4e68bf718b55a1229390961`.
  Eleven isolated commands returned the expected statuses. The installed
  CPU session ran 181 headless frames in three simulated seconds without
  changing the slot, six legacy sentinels, selected installation, index,
  receipt or selected pack. A prior build's 24-entry version 1 slot and
  backup also opened unchanged on CPU and offline HD. The sampled
  camera, bindings and display choices matched on both installations.
- Restored the legacy fixture helper's snapshot return after the
  package test detected its omission. The focused package and native
  installer tests then passed. The system interpreter used older
  numerical and image packages than the pinned generation recipes.
  The isolated verifier also needed NumPy in the interpreter's own
  environment. With CPython 3.12.6, the dependencies pinned in
  `tools/requirements.txt` and `TSE_INSTALL_TEST_EXE` set to the release
  candidate, `python -B tools/run_ci_tests.py` ran 1,111 tests in
  565.870 seconds. It reported 1,053 passes, no failures or errors and
  58 skips. Those checks require private content, optional archives,
  a separate S2 setup build or graphics validation.

Every profile was disposable. This work does not test physical controller
input, award rules, qualification, a migration from an unsupported file
format or loss of the device during both replacement and rollback.

## Combined verification with #350

Both patches were applied together to development commit `b9700e9`
in a separate checkout. The normal and opt-in release builds passed.
The normal build verified the CC0 track and car. Both builds matched
the released trace above on two runs each. All 15 native test batches
passed. The focused run of `test_s2_setup`, `test_s2_media`,
`test_installation` and `test_no_local_paths` passed all 130 tests
without skips using both builds and the offline toolchain archives.
The opt-in engine opened profiles against three existing
installations, covering CPU, GPU and offline HD. None of the three
selection files changed in content or write time.

A private package of the combined opt-in build also passed the
clean start, previous release, upgrade, rollback and reactivation
checks against v1.0.0. All twelve tracked profile files retained
their hashes throughout the changes of version.

## Milestone 3.02 review

The [15-second review](../images/s2-3-02-review.mp4) uses original
diagrams and has no captured artwork or sound. It shows the matching
61-file inventories from [six source selections](20261227_121629_s2_source_selection.md),
the active-version checks from [#350](https://github.com/danmigdev/the-screamer-experience/issues/350)
and the twelve package-level profile hashes above. The repeated package
run also preserved all twelve files across upgrade, rollback and
reactivation. The clip has 450 frames at 30 frames per second.

The installation and profile changes apply to the development branch.
The installed data and profile checks leave the gameplay selector
disabled. No change to the original progression or eligibility rules
was approved.
