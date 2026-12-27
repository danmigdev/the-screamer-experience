# #347 | Choose a local Screamer 2 installation

## Goal and observation

The [intake survey](20261226_123058_s2_media_detection.md) validated the English DOS
installation and matching disc on the development branch. The read-only probe
reports multiple roots and optional audio separately. The [setup window](20261226_170700_s2_setup_window.md)
only accepts a source path. Complete the handoff so the person preparing content
can choose the installation and see how to supply missing optional audio.

## Design

Use the existing media rules in the opt-in installer. Carry a validated relative
choice through verification, preparation and reuse. Distinguish invalid inputs
from an audio warning and keep the original files read-only. Preserve the normal
build, shipped selector, profiles, existing recipe pins and race behaviour.

## Tests and evidence

Exercise invented duplicate, nested, mixed-case, wrong-title, malformed and
unsafe inputs and the native UI and command line. Check fresh destinations for
the supported private layouts, cancellation, reuse and source integrity. Build
both configurations, check the released reference trace and record results and
any remaining limits here. Keep private media, paths and generated output local.

## Implementation

The shared setup entry point invokes the pinned read-only probe and sends its
structured result to the native progress reader. A duplicate stops the attempt
before generation. The window offers the relative roots, and the command line
lists them for `--s2-select`. A changed source clears the old choice. Revalidate
the chosen root during archive checks and at the end of both offline and GPU
preparation. Keep the optional CD notice independent of progress messages.

The two setup scripts are outside the pinned recipes, but are included in the
receipt worker identity. Retain the two exact prior worker identities from the
verified builds of `53ce529`, subject to the same tier, recipe, receipt and file
checks. No generation recipes changed. The standard release build succeeded.

## Verification on Windows

The standard release and opt-in `release s2setup` builds compiled without
diagnostics. The first round of invented worker tests needed the private
generator packages even to test rejection. The tests now isolate the recipe
environment check. The native window tests use the real verified toolchain
from the offline archives. All 46 focused tests and all 15 native batches
passed.

| Check | Observed |
| --- | --- |
| Recognition and choice | An unrelated title, unsafe paths and corrupt headers were rejected. A two-copy ZIP prompted without choosing a default. The native list and CLI accepted a mixed-case selection with an accented character and leading hyphen. All ten long CLI choices were visible. |
| Fresh CPU setup | Used separate empty destinations with a matching prepared generation. Tested a nested directory, original ZIP, two-copy ZIP, ISO data track, and the same disc selected through either BIN or CUE. All six decoded 142 archives and produced identical inventories of 61 files. Each independent installed check reported 12 layouts and 20 cars. |
| Optional audio | The CD notice persisted after successful selection on a data-only copy. The mixed-mode pair and the ZIP containing it had an index. The test only checks discovery. No audio was imported or evaluated. |
| Recovery | An invalid selection left the active pointer intact. Cancelling and retrying an upgrade retained both selection files and their timestamps. The earlier CPU, offline HD and GPU receipts all passed full verification. A separate GPU import from an explicitly selected root passed all 24 pack checks. |
| Read-only inputs | All 147 input file digests and last-write timestamps matched the initial inventory. |
| Shipped game | Both builds passed 436 assertions across 14 menu scripts each and matched the released command-line trace twice each. SHA-256 `337e023d14f31f9689b0ec166ab2d47d0fcc0e3f9b60ac5cbdcda2f69e992d48`. |

The directory and ISO were prepared privately from the same owned edition.
These checks do not qualify other languages, physical drives, new editions
or the public game selector. The generation and import tests used existing
verified outputs. They did not rebuild the artwork from scratch.

## Suite and delivery

The initial system Python run reported mismatched generation dependencies and
an isolated verifier process that could not import NumPy. Repeated the CI
modules in six groups using the pinned packages. Of 1,111 tests, 1,061 passed
directly. The 49 skipped cases passed with the local fixtures and GPU. The
remaining isolated process test passed in a local virtual environment with
the pinned packages, as part of a 77-test run. Checked every outstanding
test ID against the passing results. The system Python installation is unchanged.

The final opt-in build repeated the fresh two-copy window test and the
cancel, retry and reuse checks. The ordinary build excludes the new option
from help and refused the opt-in commands. The local change applies to
`53ce529`. It includes only source, invented tests and documentation.
