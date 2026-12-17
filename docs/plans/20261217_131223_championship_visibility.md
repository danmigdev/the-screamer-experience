# Championship availability on the main page (#142)

## Goal and observation

Follow decisions 9 and D10. The full five-line page and its navigation
were measured in the [original menu study](20261203_203025_s1_front_inc3a_menu_scene.md).
Partial installations and mouse input are host features. At the start
of this change even a single installed course exposes the championship.
The live window also discards mouse input on the cube page, although
scripted pointer events already reach the front end.

## Design

Check each required forward slot through the installed-track lookup.
Keep this independent of profile awards. Preserve the word indices and
pack the visible lines around the existing centre using the same row
pitch as SPECIAL MODES. Project the mouse onto those settled rows using
the menu camera. Ignore clicks during fly-in, page changes and departure.
Keep this limited to the main page. The remaining pointer navigation and
back arrows belong to the separate mouse card.

## Verification

Test five and six forward courses, a missing middle course with a reverse
replacement, and a single-course development index. Check row order,
pointer targets, page transitions, ESC, idle return and title sounds.
Run native layout tests and scripted menu tests with invented files,
then the shared regression for this batch.

## Results

The page alone passed 519 native checks and 17 front-end tests. The
mouse targets were tested by projection and scripted events. Physical
cursor movement on the interactive window remains a manual check.

The shared #138 and #142 release build passed both CC0 pack checks,
all 12 native suites, 667 Python tests with generated content and 486
installed menu checks. The developer test was corrected to move from
the first course to the reversed one before checking focus. Packaging
passed after the SDK notices were restored to the isolated build.
The real menu sounds passed with the local disc. With genuine sounds
and the synthetic music fallback, the leave cue retained 0.798 of the
music against a diagnostic threshold of 0.8. That separate combination
still needs investigation. The synthetic pack suite passed.

Two 12-second classic autopilot races matched an unchanged local build
of v0.8.0 byte for byte with the same compiler, content and options.
The forward trace differed from the published binary at the end of the
run even with unchanged source. The reverse trace also matched the
published binary. SHA-256 for the local reference and candidates follows.

| Race | Physics trace |
| --- | --- |
| MAP1 | `46f3a5a6845f466b05c17d1ceccf23b2298fb55fea956e95e1f2f6f7cf1719fe` |
| MAP1I | `e8f730ca0ab405d4e65a851fa5887d1af4c7138a9fb0422be004b5cfce517f7a` |
