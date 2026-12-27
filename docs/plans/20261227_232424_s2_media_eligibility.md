# #394 | Distinguish index coverage from audio verification

## Goal and scope

At `0ede14c`, check whether a declared disc index can be confused
with checked disc data or verified audio. The [intake evidence](20261226_123058_s2_media_detection.md)
covered an installation and matching disc data from one English DOS
copy. The [cue review](20261227_224238_s2_cue_boundaries.md) checked
declared sectors and sizes. Neither establishes audible content.

## Method

Trace which source checks run for installations, ZIP companions,
standalone discs and absent or invalid optional inputs. Check report
fields and failures on reread. Preserve the existing status, order,
sector mapping and missing-source behaviour. Make the actual evidence
explicit without changing the pinned intake or authorizing playback.

## Verification

Use synthetic text metadata, mocked source selection and callbacks
that fail on image or sample reads. Check complete and partial indexes,
data-only and invalid cases. Reconcile results with existing aggregate
reports. No actual media, content generation, playback or engine runs.

## Findings

The original inventory could assign all seven slots from a companion
CUE and declared size. No playback consumer uses that result. Its
`data_track_checked` flag incorrectly depended on the presence of
audio and was false for a standalone data-only disc. In another
invented case, the selected CUE changed to name a different sibling
after intake. The second image still yielded seven assigned slots.

The [inventory](../../tools/s2/s2_audio.py) now distinguishes these
checks in the disc report.

| Field | What the value establishes |
|---|---|
| `data_track_checked` | Intake recognized a standalone source through its data track. This also applies to data-only ISO or CUE inputs. It stays false for companions to an installation in a ZIP or folder. |
| `index_validated` | The declared audio intervals passed the CUE and size checks. Both complete and partial slot coverage can pass. Unavailable references stay unassigned. |
| `playback_verified` | Always false. A slot identifies a declared track only. |
| `format_source` | `cd-da-standard` identifies the basis of the reported rate, channel count, bit depth and sectors per second. |

Compare standalone CUE bytes and the declared image size before and
after intake. On a changed sheet, reject the audio index before
following a different image name. On either mismatch keep the bank,
report an invalid index and leave all slots empty. The data-track
flag still describes the initial standalone intake. Equal metadata
cannot detect a same-size payload replacement or prove that the
companion belongs to the installation.

## Verification

At `0ede14c` with these changes, Windows and Python 3.12.6 passed 17
checks without skips. From `tools/`, run the [cue metadata class](../../tools/test_s2_audio.py),
the five disc-only `InventoryTests` below, and `test_no_local_paths`.

```
python -B -m unittest test_s2_audio.CueMetadataTests test_s2_audio.InventoryTests.test_invalid_race_slots_never_target_data test_s2_audio.InventoryTests.test_indexes_exclude_data_and_do_not_add_pregap test_s2_audio.InventoryTests.test_index_rejects_non_audio_references test_s2_audio.InventoryTests.test_sector_and_cue_bounds test_s2_audio.InventoryTests.test_missing_track_is_unavailable_without_substitution test_no_local_paths
```

The redirect test resolved only the first sibling after the fix.
Six changes to a name, start or image size across the two standalone
input paths all left zero assigned slots. A separate in-memory sweep
used every seven-slot combination of one present and one missing
track for ZIP, directory, CUE and BIN source descriptions. All 512
reports matched the expected slots. Four were complete and 508
partial. None verified playback. Only the 256 standalone cases
reported a data-track check.

The tests simulate intake results. Image and sample callbacks cannot
read payloads. Pinned readers and recipes are unchanged. Keep #394
open for independent rate, channel, loop, vehicle and cue observations
on the approved edition. No new edition evidence was gathered.
