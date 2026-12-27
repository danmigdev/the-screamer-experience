# #403 | Exercise failed rollback and reactivation on private packages

## Goal and evidence

The [previous package check](20261227_181936_s2_profile_upgrades.md)
compared the profile tree after successful upgrades and version switches.
The installed engine validates a destination manifest before selecting it.
The existing synthetic rollback test checks the pointer after a damaged
content file. The package check has no equivalent failed rollback or
failed reactivation with both games' profiles present.

## Design

Test a changed copy of the candidate ZIP against its original checksum
before any installation. In the disposable upgrade fixture only, append
whitespace to the inactive version manifest to invalidate its digest while
retaining valid JSON. Require the precise native failure and check the
active pointer, launcher, metadata and profile bytes. Launch the still
selected version through the installed headless menu path. Restore the
exact fixture bytes, retry the switch and repeat for the other direction.
Keep the original packages, prepared inputs and user installations untouched.

## Verification

Run synthetic package and installer controls and an isolated offline upgrade
using the local private package, v1.0.0 and the prepared QA content. Verify
input digests and each seeded file at every transition. Document recovery
guidance and outstanding prerequisites. No release, download, playback,
real user profile or clean-machine claim.

## Results

On Windows with Python 3.12.6 the checker at `501d051` plus this change
used the previously packaged combined opt-in build. The candidate ZIP had
SHA-256 `830f5361466dc98ddda9289e959e22a9303c381c347065f2b9c2bd73434fdb0d`
and its engine had SHA-256
`433e7c0b04730887cb224b600dd25a5fb9eccef261e6f69c17f1738abb80898e`.
The v1.0.0 ZIP had SHA-256
`0cbe1751d435dd69d5063ae5ffaf4c2163f2dd5bfadc1ca72154eb10a9fab4d6`.
Both contained eleven allowlisted files. An altered copy of the candidate
failed its original checksum before extraction. No changed program ran.

The private run imported prepared S1 CPU recipe v107 on both releases.
The local input check verified the two ZIP hashes, content manifest, 372
generated files and 31 original inputs before and after the test. File sizes
and timestamps also matched, including both checksum lists. The disposable
installation was removed after the run. No other installation was selected.

Seven headless installed menu tests passed using `tests/menu/s1_audio.txt`.
The script exercises settings without an audio device. It ran on a fresh
candidate, the previous release, the upgrade, the candidate after refused
rollback, the restored previous release, that release after refused
reactivation and the reactivated candidate. Both refusals reported
`Installed version manifest changed`. The current pointer, installation
metadata, launcher and all twelve profile files retained their hashes
through each refusal and the following menu launch. The profile hashes
also matched after every successful switch.

The previous engine saved settings. The checker seeded the remaining
legacy files, including opaque recording fixtures. The candidate used
an invented local catalogue to set keyboard, pad, display and camera
preferences in three real optional slots. It inspected the other slots,
refused a newer schema, diagnosed a truncated primary and explicitly
recovered it while retaining both the earlier good bytes and the damage.

| Disposable folder | Files checked |
|---|---|
| `profiles/default/` | `settings.json`, `s1_profile.json`, `records.json`, `s1_ghost_t1.s1gh`, `s1_ghost_t1.s1gh.bak`, `s1_replay_t1_1.s1rp`, `ghosts/test.bin` |
| `profiles/optional/` | `slot-s1-7.json`, `slot-s2-7.json`, `slot-s2-8.json`, `slot-s2-7.json.previous`, `slot-s2-7.json.bak` |

The focused run passed 14 checks without skips. It covered
`GenerationPayloadTests`, `ReleaseUpgradeTests`, the native installer
tests for profile preservation, interrupted publication and refused
rollback, and `test_no_local_paths`. The [recovery instructions](../INSTALLATION.md#if-a-switch-fails)
describe what remains usable after a failed switch.

This private package predates the current source checkout. A release
candidate still needs its own review. The development machine already
had the dependencies. Fresh offline generation, a clean user and machine,
other supported previous versions, optional libraries, actual two-title
installation and removal, physical gameplay and #399 remain open.
