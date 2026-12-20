# Measure dashboard details in the supplied cockpit pictures (#154)

## Evidence and scope

The maintainers closed #152 and #153 because their draft detectors left
50 of the 121 inventory details unmodelled across the original pictures.
The remaster uses sampled materials on the dash. Anything omitted by the
builder disappears. The project's own preserved branches contain the
draft detection rules and invented tests. They are a starting point for
measurement, with no draft recipe or layout table imported.

Work on the six body-matched cabins through the fitted cockpit builder,
starting with the Tiger and Bullet. Use only the original local pictures,
their masks and measured gauges. Keep positions, colours and counts from
individual cars in the private inventory. Compare detection overlays with
the actual sheet and inspect remaining details directly. A partial match
must be reported as such, never silently replaced by old hand positions
or a generic control added at an unverified location.

## Design and verification

`measured_details.layout(art, spec)` takes the art and output of
`Art.layout`. Preserve the measured shape, material samples, working
gauges, and DashKit's existing texture and lighting functions. Detect
round and rectangular details and extend those rules where the source
images supply sufficient evidence. Keep the results in the same schema.
Run invented-image tests, retain private per-car measurements and report
the verified matches, gaps and evidence to the fitted-cabin and integration
owners. No recipe, installed assets or engine changes in this branch.
Private work remains in `work/154_measured/20261218_152206/`.

## Result

The six matched original pictures contained partial rows of lamps, vents cut
by the edge of the sheet, switches, fasteners, radio displays, a coiled lead
and crossing braided hoses that the earlier rules did not identify reliably.
The new rules require image evidence such as repeated spacing, a shared lamp
housing, two matching screw templates or a second material crossing the gap
between sleeve segments. The clipped round outlets have rims but no inferred
slats. The original symbols on a control panel stay together on its inset.

The CPU rerun through `layout` reproduced the privately inspected overlay
measurements on all six original pictures. It retained every measured gauge,
found the 104 inventoried details and identified three additional details,
two housing fasteners and a further sleeve. Each private file ending in
`-measured.png` shows the fit on the original sheet and the corresponding
`-verified.json` contains the measurements. The earlier hand tables are used
only as an inventory for this check. They are never used as a fallback.
Assembly, night lighting and view-dependent appearance still need inspection
with the integrated cockpit builder and the maintainer's visual review.

All 29 invented-image tests passed in `tools/test_measured_details.py`,
including false matches, partial shapes and nonmutation of the input layout.
The module is registered in `tools/run_ci_tests.py`.
