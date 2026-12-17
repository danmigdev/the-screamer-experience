# Installed track sets and HUDs (#108, #109)

## Milestone goal

Finish All tracks in related batches with one regression session per
batch. The contributor workflow is on main through #173. This batch
establishes the installation contract used by the forward circuits and
the later reversed layouts. Next come animated textures and forward
tracks (#107, #110 to #114, #15), observation of reversed layouts and
moving scenery (#115, #118), motion (#119, #120, #18), reversed layouts
(#116, #16) and the coverage audits (#117, #17, #171). Include only the
track unlock and scenery visibility behaviour needed from #31 and #49.
No release or tag is planned for this work.

## Current behaviour and design

The schema 1 local receipt names a single SCRM and its companion files.
The installed index supports multiple sets already. The runtime still
looks for the shared HUD filename even though a set can name its table.
The current stage reads one palette and one set of radar walls.

Keep schema 1 and its existing HUD names valid. Schema 2 uses one flat
content directory, one optional shared front-end pack and an ordered
nonempty `tracks` list. Each row has `track`, `hd_table`, `hd_texture`,
`cockpit`, `driving_data`, `cameras` and `hud`. All are relative names
using that track's stem. The HD files end in `_hd.bin` and `_hd.png`.
The HUD trio ends in `_hud.bin`, `_hud.png` and `_hud.json`. Check
every row at staging, activation and installation check. Reject duplicate
tracks, mismatched identities and missing or crossed paths. Preserve
receipt order and the original selection behaviour. Change neither
historical recipes nor single-track driving.

## Verification

Compare the HUD of two original races at the same moment using private
DOSBox picture capture before choosing the palette rule. Measure in the
native capture and keep the raw frames local. Test generation on invented
members for two circuits. Use invented installed content with one, two
and three circuits, legacy compatibility and deliberate corruptions.
Check both current recipe locks, compare the CPU output against the
previous 167 files, then use a shared build and regression session with
menu scripts and deterministic race comparisons.

## Palette measurement (#109)

Ran the original from an isolated profile in DOSBox 0.74-3, high
resolution, maximum cycles, standard game, same first automatic car and
outside camera. Used the original menu shortcut privately to reach the
last circuit. Compared indexed PNGs at the second red lamp, before any
throttle, on forward circuits 1, 2 and 6. On every capture the embedded
palette matched that circuit's COL at VGA precision. This is observable
in the PNG without reading memory or the original executable.

Matched the opaque label and tachometer masks from the local extraction
to the captured pixels, accounting for the 400 to 480 line display
stretch. Compared only positions where both frames show the source
index. The first two circuits showed no change in those elements. The
first and last showed identical labels, but 212 of the 5,091 matched
tachometer pixels changed colour. The stage must use each circuit's own
palette and radar walls. No captured palette or coordinates go into the
runtime. This observation covers the external camera at the start.

## Implementation and verification

The installed version envelope stays at schema 1 with content_schema 2
and first-track aliases. Existing bootstraps validate the inventory and
can launch the updated version. The current engine validates every row
and the derived index. Verified both a fresh installation and an upgrade
retaining the v0.7.2 bootstrap using a converted local one-row receipt.
Seven new installer tests cover the full lifecycle with invented sets,
including activation, rollback and deliberate corruption. Nine index
tests include ordered receipts and the legacy development workflow.

The new Real-ESRGAN v28 and CPU v29 source locks change only the HUD
converter and generation script. Independently generated all six HUDs.
Their binary tables were distinct. The first five atlases matched each
other, the sixth differed. The new first-track HUD binary and PNG match
the legacy pair exactly. Only the manifest references change when the
per-track naming option is selected. All 167 single-track CPU files
matched CPU v28 byte for byte, excluding the two provenance receipts.

The release configuration build, all 11 native suites, both CC0 sample
checks and 629 Python tests passed with no skips. All 893 checks in 16
menu scripts passed. The eleven command-line comparisons with v0.7.2
matched for the deterministic columns, race logs and replay outputs.
The pre-existing body alignment checks on Classic C and D failed on
both builds without a trace difference. No release was created.
