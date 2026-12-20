# Original gear indications on each dashboard (#154)

## Observation

The first private driving comparisons on the fleet candidate show the
selected gear switching on the first two dashboards. On the other five
the selected gear never lights, including on the display explicitly
marked for it. Inspect the original cockpit art together with the local
cockpit records and sprites for neutral and all forward gears. Confirm
their roles and registration for each car before building those parts.
Keep decoded images and measured values private. Compare with the game
in motion where possible.

## Design

Use the player's existing cockpit records and sprite artwork to locate
and size the selected lens or glyph. Fit it to the measured instrument
surface with the active cabin projection. Retain the original art on
the lens and draw the selected gear with the existing engine switch.
Reused anchors must work without erasing unlit faces or drawing a second
copy of an existing gear. Keep both basic and high-definition generation
paths and both paints coherent. No changes to driving, camera or controls.

## Verification

Use invented records and artwork for bounds, duplicate anchors, missing
or mismatched inputs and switching tests. Check the original local art
against generated parts for every model at neutral and in motion. Compare
the cockpit sidecars, meshes, palettes, poses and non-cabin files against
the previous fleet candidate and verify the rendering at night. Pin new
recipes, rebuild the setup payload, verify the clean generation and
installation and update the private comparisons before requesting review.

The original high-resolution cockpit lists start with a sprite bank and two gauge pivot rows. The remaining records give top-left anchors, with one for neutral and one for each gear. The final row can be unused even if its coordinates are nonzero. Bound the bank by the gearbox count in the same file. On fourteen prior captures of the original the gear regions matched the locally composited pixels exactly. Direct inspection shows separate lenses, lit vertical strips, dark LCD digits and a shared status window. These are local observations, with private face and state comparisons. Preserve the approved steering fit when the gear indicator is inside an existing panel. The first implementation reuses the existing gear switch and each measured panel frame. Check the single-speed status semantics separately.

Local fleet evidence, 17:05. On v71 a fresh, isolated installation matched all 357 hashes, all 31 source checks and 79 build steps. The thirteen real selections passed 312 assertions. All twelve layouts validated all thirteen paints. A copied, byte-verified binary pair that could resolve the original CD passed all 880 Python tests with zero skips, alongside the twelve native suites. On the full 130-second race the contact trace matched the earlier baseline but lens placement failed on the single-seat car. Using the source contact panels for lamp fitting then passed every one of the 156,020 width and aim checks in a fresh native run. The same candidate passed all four impact cases and the Shadow verification across 98,432 tyre poses. Keep that evidence separate from the wheel/body and dashboard changes still in progress.

The first live panel trial used the actual race clocks and gearbox, and all thirteen paints validated. The previous shell, mirror and wheel bytes and camera data were unchanged. In a separate controlled trial the original single-speed status followed neutral or engaged gear through launch, lift, braking and restart. The other instruments use the per-model bank size, including a list with an extra anchor belonging to no active gear. Retain differing inactive pixels on the alternate panel too. Only the speed-based preview fallback clamps its estimated gear to the display range. Fresh production recipes v72 and CPU v73 pin these changes. They require their own installation, live gear comparisons and regression pass before final approval.
