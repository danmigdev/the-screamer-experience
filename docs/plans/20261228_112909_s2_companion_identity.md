# #394 | Keep companion disc metadata consistent during inventory

## Goal and observation

The [index contract](20261227_205335_s2_audio_index_validation.md)
requires structural errors to fail while preserving the bank and
empty slots for unavailable tracks. The [eligibility review](20261227_232424_s2_media_eligibility.md)
already checks a standalone CUE before and after intake. The folder
and ZIP companion paths can read two different valid sheets.

On `0257ed6e4f`, an in-memory change to a valid sector offset or to
a different valid sibling of equal size passed the inventory command.
Both returned zero with all seven invented references assigned. An
invalid index on the second read failed. A present data-only companion
with a one-byte or partial-sector declared image also returned zero
because intake classified it as missing audio before checking its length.

## Design and verification

1. Compare the selected companion's CUE bytes across intake and
   inventory. Use only declared image sizes. Preserve the existing
   source-selection, ambiguity and path checks.
2. Apply the existing metadata bounds to a present data-only pair.
   Keep valid data-only sources, absent optional files and missing
   tracks available as explicit omissions.
3. Use invented metadata with payload reads forbidden. Test valid
   and changed sheets, malformed lengths, missing and ambiguous
   companions and selected roots. Check that the CLI preserves the
   usable bank, reports no assigned slots on failure and returns 1.
4. Run the focused inventory, intake, archive and path checks. Keep
   the pinned readers, recipes and setup unchanged. No listening
   tests, game data, media extraction or original programs are needed.

## Result

The [inventory](../../tools/s2/s2_audio.py) records a SHA-256 digest
when intake reads a companion sheet. It compares each subsequent
read by catalogue name. A changed sheet fails before resolving any
different sibling. For folders, check the selected image length again
against the catalogue. For ZIPs use the recorded member length.
Neither path reads the companion image. A catalogue with multiple
installations retains separate identities even for identically named
sheets in different folders.

Intake intentionally allows setup to continue without audio. Its
`missing` status covers a data-only CUE and a supplied image as well
as an absent companion. For a supplied pair the inventory applies the
existing [sector bounds](20261227_224238_s2_cue_boundaries.md).
A valid data-only image still yields `missing` and exit 0. A partial
sector, an image too short to contain the required descriptor or an
oversized image yields `invalid` and exit 1. This checks only the
declared length. It cannot verify the descriptor's contents.

## Verification

On Windows with Python 3.12.6, the new controls first reproduced nine
false successes. They covered two valid sheet changes on each of the
folder and ZIP catalogue paths, a changed folder image size, and
four malformed data-only lengths. After the change all 79 checks
passed without skips from `tools/`.

```text
python -B -W error::ResourceWarning -m unittest test_s2_audio test_s2_media test_s2_archives test_safe_scrdat test_no_local_paths
```

From the checkout root, `python -B -I tools/s2/s2_generation.py`
confirmed all 69 pinned tool inputs and the prepared dependencies.

In a separate temporary two-root directory check, real catalogue
discovery and CUE reads ran against invented files with stubbed sound
tables. The stable sheet assigned seven slots. Changed offsets, a
different same-size sibling, an altered length and a partial data-only
image each failed with zero assigned slots. A valid data-only image
reported missing audio. An audit hook saw zero BIN read attempts.

The inventory cannot detect a same-size payload replacement or prove
the source of a companion. The [edition evidence](20261227_232424_s2_media_eligibility.md)
and the independent observations required for cue selection, engine
assignments, channel meaning and audible loop behaviour remain open.

## Follow-up on standalone data-only sheets

The same intake status covers a standalone data-only CUE and a plain
ISO. Only the CUE has selected sheet bytes and a declared image size
to compare again. The early return for missing audio skipped that
comparison and the metadata-only duplicate pregap check.

An in-memory fixture with an invented ISO directory and sound tables
reproduced this through the command's actual selection and parsers.
With two pregaps on the data track both CUE and BIN entry points
returned success despite the index verifier rejecting the sheet.
A changed sheet and an extra complete sector between initial selection
and intake also went unnoticed. A static partial final sector already
failed during intake.

Reuse the existing recheck for a selected standalone sheet. Exercise
the static malformed case, sheet changes and changed sizes with invented
metadata, including unchanged one-track sheets and an ISO control.
Preserve the bank and leave all slots unassigned on metadata failure.

The two new tests reproduced six false successes before the change.
After the change, CUE and BIN entry points reject two pregaps on the
same track and retain the bank with seven unavailable slots. An
unchanged sheet with zero or one pregap still returns success with
missing audio, as does a plain ISO. The selected data-only sources
also reject sheet changes and whole-sector size changes on reread.

The same five suites passed all 81 tests without skips. The recipe
check confirmed all 69 inputs and prepared dependencies again.
A separate in-memory run passed 13 checks using both entry points,
the original project parsers, invented tables and an ISO control.
This closes the metadata discrepancy only. No protected files,
recordings or game runs were used.
