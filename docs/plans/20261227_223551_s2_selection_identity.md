# #362 | Verify installed selection identity

## Goal and observation

An offline selection identifies a layout and car. Its set and owner
must agree with the installed catalogue, even if labels repeat or a
previous choice becomes stale. No original eligibility, presentation
or player controls are inferred from the developer lookup.

## Design and verification

Review the catalogue reader, installed verification, offline lookup
and existing synthetic tests. Reproduce a specific mismatch before
making a narrow correction. Exercise valid and stale selections,
misordered sets and ambiguous identities with invented fixtures.
Preserve the public selector, authored recipes and unrelated titles.
Record build, private checks and remaining evidence here.

## Installed catalogue contract

The generator assigns each S2 car an ID derived from its body part.
The position in a set identifies the model owner. Set order and
display labels can vary. The generator also derives the layout ID,
sky and both scene names from a single base and lighting choice.
The old installed check compared unordered rosters and file hashes,
which accepted a correctly sealed index with the wrong model order.

Validate these relationships while checking an installed version,
both before activation and on a direct load. Use the existing header
and part reader, with the generator's limit of 4,096 records and an
early return before racing-line samples for S2. This reads at most
262,204 bytes of metadata per scene in addition to the existing full
file hashes. Leave the S1 reader's default behaviour, loose catalogue,
disabled public option and authoring tools unchanged.

## Evidence

The invented installation binds every change to fresh file hashes and
a matching version receipt. The baseline opt-in executable (SHA-256
prefix `7b9a846bfba0`) used the same installation, catalogue and profile
sources as `fb3ee44`. On that build, nine malformed
cases per tier passed both a profile lookup and a maintenance check,
giving 54 false successes across CPU, offline HD and GPU. Duplicate
IDs were already rejected. The controls include a complete set swap,
identical captions and stale selections.

The patched `build.bat release s2setup` executable (SHA-256 prefix
`3dfecd856ac4`) rejected all malformed entries and accepted both
sets with reversed set order. The focused run used Python 3.12 with
`TSE_S2_SETUP_TEST_EXE` and `TSE_INSTALL_TEST_EXE` pointing to that
build. It covered the four installed catalogue tests in `NativeSetup`,
`SetupPayload`, `test_s2_coverage`, `test_s2_mode_boundaries`,
`test_content_index`, `DrivingDataInstallationTests` and
`test_no_local_paths`. All 46 tests passed.

Private read-only checks used the supported previous workers. Separate
day and night queries returned the exact requested profile IDs for all
three tiers. An additional older offline HD installation outside the
accepted worker list failed both queries on the baseline and this build.
The selection files remained byte-identical.

This verifies the offline binding only. The original team sequence,
restrictions, paints, bonus eligibility, preview, controls, translated
labels, launch and return flow still need independent evidence and
their prerequisite cards. No gameplay or new game visuals were used.
