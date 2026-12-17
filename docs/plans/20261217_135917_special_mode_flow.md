# Special mode flow for #29

## Goal

Make the two remaining P7 lines playable on tracks with the required
generated content. Keep the existing solo time trial and ordinary
race flows intact.

## Measurements

The [#135 observations](20261217_131930_special_mode_observations.md)
record twenty isolated DOSBox sessions using the supplied copy, native
640 Ã— 480 PNGs, AVIs and captured sound. The original opens the name
ring directly from either line, then track selection, car selection,
loading and a single lap. Backing out of the name ring retains the P7
line. The starting view matches solo G3 at all 12,090 pixels of the
static road comparison. The map edges differ from the ordinary tenth
position by five pixels. Use the same ninth slot as solo G3 on this
evidence. The position counter itself shows first with no opponents.

After a non-perfect successful finish the original shows `GAME.TXT` 14.
Expiry shows 22. Three observed finishes reached the retry prompt
after 354, 354 and 355 frames at 70.007141 Hz. The first retry choice
starts a fresh run without selection screens. The other returns to the
main page with the P7 parent selected. Reopening retains the chosen
line. First-track record tables were unchanged after the measured
finishes. No ghost appeared in a subsequent G3 resume.

## Design and verification

* Filter the P7 choices and the selectable tracks by available layouts
  and clock data. Read labels from the user's menu keys.
* Share the name, track, car and loading screens. Keep the new launch
  arguments separate from time trial recording, replay and record entry.
* Exercise both new modes and old paths with synthetic native menu
  tests, then run focused scripted navigation where content permits.
  Leave the complete regression to the shared batch.

## Menu implementation and evidence

The P7 page caches one compatibility check per unlocked layout during
each visit. A drivable track with both layouts and five valid clocks
enables both lines. Their track rows reuse that check. The prior G3 row
keeps every playable track. Both new modes use the solo starting slot
with their own launch flag. A retry preserves the selected difficulty
and clears the lap target. Only G3 can read or write a ghost.

All 459 checks passed in `tools/test_s1_menu.bat`. A separate native
runner linked the production menu, installation and prop code to
`RunMenuTest`. All 15 scripted tests from `tools/test_s1_front_flow.py`
selected for this runner passed with invented content. The new
`s1_cones.txt` checks the P7 selection and return paths, options, launch
flags, retries and preservation of records and a previous ghost.
`s1_cones_filtered.txt` exercises valid, legacy, locked and invalid
layouts together. A truncated timing header also keeps the previous
G3-only page. Preview, offline audio and full engine checks remain
part of the shared regression.

## Timing data and rules

Add a versioned block after the prop header with seconds per
difficulty file from the fourth TRACK_DATA field. Check the values
at generation and load time. Use this same refill for both modes.
Preserve existing tracks and prior recipes, expose the new choices
only for complete layouts. Issue fresh CPU and GPU recipe revisions.
Add the measured one-second cone award once per placement. Use each
gate's own award once on a crossing of the gate segment.
A strike and an award can coexist. Track every gate and every
knockdown separately for the perfect result. The perfect condition
and the single-award rule come from #29. Neither was reached twice
in the captures. Check the model with invented data and compare
scripted race clocks, result lines and replay choices.

## Runtime results

Each gate test sweeps the car centre across the segment defined
by its standing posts. It accepts a first crossing in either direction
within the marker radius and the same vertical band as prop contacts.
A respawn cannot count as a crossing. No direction restriction was
established in the captures.

All 12 output files from a new CPU prop pass matched the previous
geometry, layouts and texture bytes exactly. Each gained the version
change and five local awards. All 73 focused generation tests passed.
A release build passed 182 native scenery and challenge checks,
including the clean sweep and strike-plus-award cases. With real
layouts the line follower collected four consecutive cones and passed
a gate with a post contact. Two 15-second recordings at 60 Hz show
the time credited during those passes. The line follower ran short
of time on this route. The finish and retry tests use invented
generous refill times in disposable files so their outcome does
not depend on the driver's aim. Expiration, missing layouts and
incompatible modes were also exercised.

## Shared verification on 17 December

The combined release build passed all twelve native suites, both CC0
pack checks, 680 Python tests with no skips and 486 installed menu
checks. A first pass found a navigation script assuming five main
rows on an incomplete installation. The script now finds the special
modes relative to the final options row. All 680 tests passed on
the rerun. The 12-second command-line physics traces matched the
local v0.8.0 baseline byte for byte. The SHA-256 digests were

| Layout | SHA-256 |
| --- | --- |
| MAP1 | `46f3a5a6845f466b05c17d1ceccf23b2298fb55fea956e95e1f2f6f7cf1719fe` |
| MAP1I | `e8f730ca0ab405d4e65a851fa5887d1af4c7138a9fb0422be004b5cfce517f7a` |
