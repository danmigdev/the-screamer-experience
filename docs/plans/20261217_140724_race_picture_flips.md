# Race picture orientation and menu effects

## Scope

For #32, measure the original's race picture, steering direction and temporary effects. Implement just the two image orientation switches in the post stage. The menu dispatch, steering, persistence, object layouts and race wiring are separate parts of the batch. Follow the typed input observations for #139 for identifying data rows. Use one-based ordinals for observations. Keep the text out of every log, test, capture and document.

## Measurement

Use the supplied copy on an isolated DOSBox 0.74-3 desktop at 640 × 480 with no skipped frames. Preserve source hashes. Supply menu entries from the user's data privately in memory. Compare the same camera at rest and during an ordinary turn against a fresh control. Inspect the instrument cluster, road edges, countdown, cockpit and HUD separately. Repeat matching, restart a race, return to menus and exit to distinguish toggles, one-way changes and saved effects. Use only visible pictures, audio and timestamps. Repeat critical controls three times and record uncertainty.

## Design and verification

Follow the existing post-processing sequence and preserve its default path. Locate the final scene sampling point before drawing the HUD. Verify all four orientation combinations using invented input. Compile the affected shaders locally and run a focused CPU test. Keep generated files and captures under ignored work folders. The parent branch handles full integration and shared regression.

## Observed behaviour

On a fresh profile choose normal play, the first forward circuit, the default automatic car and the chase view. After the stationary camera checks, hold the accelerator for 0.36 s, then also hold Right for 0.48 s and continue accelerating past the first verge. DOSBox 0.74-3 used maximum cycles. Each test supplied the menu input from the local data, then verified the completion sound in the native 44,100 Hz mixer WAV as in #139. The images came from native 640 × 480 screenshots. Different capture times move the sky, distant cars and timer digits.

All row numbers in this document start at one. The menu event introduced in #139 uses an index starting at zero.

| Entry sequence | Audible completions | Result at the grid |
| --- | ---: | --- |
| No entries | 0 | Upright world and normal right-side boards. The timer counts down. |
| 3 | 1 | Blue four-wheeled props occupy the board positions. |
| 4 | 1 | Wooden crates occupy the board positions. |
| 5 | 1 | The timer stays at the same value while the rest of the race runs. |
| 8 | 1 | Horizontal flip and reversed physical steering. |
| 9 | 1 | Vertical flip with normal steering. |
| 3, 4, 5, 8, 9 | 5 | Crates, frozen timer and both axes flipped. |
| 4, 3, 5, 9, 8 | 5 | Blue wheeled props, frozen timer and both axes flipped. |
| 3, 3, 5, 5, 8, 8, 9, 9 | 8 | Blue wheeled props, ticking timer and normal orientation. |
| 4, 4, 5, 8 | 4 | Crates, frozen timer and a horizontal flip. |

Rows 3 and 4 select a replacement with the latest selection winning. Repeating the selection leaves it active. Rows 5, 8 and 9 toggle independently. Two picture toggles together rotate the world 180°. The same Right input moved the car towards the physical left brick wall with the horizontal effect enabled and towards the right grass verge with it disabled. The race text, starting lamps, radar and speed display kept their usual positions and reading direction. The menu, selectors and retry question also remained upright.

For the horizontal-only check, compare stationary chase screenshots against the unmodified stationary chase. In the 373 × 342 pixel rectangle starting at (142, 62), reflect each candidate back to normal and count pixels where all RGB channels differ by less than three levels. The three horizontal-only trials matched 83.3%, 81.6% and 83.5%, median 83.3%, range 81.6–83.5%. Direct comparison without correcting the horizontal direction matched 24.2%, 23.7% and 23.9%. Moving scenery and differing props prevent complete agreement.

For the cockpit check, wait 2.55 s after a 0.18 s F2 press and 1.8 s after an F1 press. The central 305 × 290 pixel rectangle beginning at (165, 100) matched between F2 and F1 at 88.3%, 85.9% and 86.2% with the vertical effect active, median 86.2%, range 85.9–88.3%. These trials cover vertical alone and both orders of the two axes. No dashboard was visible in those F2 samples. Four controls with the vertical effect off matched 0.7%, 0.7%, 1.0% and 1.0%. The F2 dashboard was visible in those controls, and the 340 × 168 rectangle beginning at (150, 312) was identical across all four, including both horizontal trials.

With 3, 4, 5, 8 and 9 active, Escape and an affirmative retry retained the same crates, frozen timer and picture direction. A second Escape, declining retry, returning to the main page and starting another normal race retained all three results. Restarting DOSBox with the same writable copy restored the boards, ticking timer and ordinary picture. The separate second-circuit control for #132 observed the frozen timer hold at 15 seconds before the line and at 43 seconds afterwards. It can still receive the checkpoint update.

## Saved effects checked with #31

For each isolated control, start with a new writable copy and no saved choices. Complete the indicated rows on the main menu. Press Escape at that menu and wait for the game and DOSBox to close naturally. Relaunch the same copy without re-entering any rows. Use the options page and move along each selector until a further Right input leaves the last choice in place. Allow 0.70 s between movements and inspect the resulting pictures.

| Entries before exit | Observation on relaunch |
| --- | --- |
| 1 alone | A thirteenth car appears after the twelve ordinary choices. |
| 2 alone | Six forward courses are available. The selector stops at the sixth and the new-course notice blinks. |
| 7 alone | Six forward and six reverse courses are available. The selector stops at the twelfth and the notice blinks. |
| 6 alone | The highest difficulty is immediately selected. Advancing once gives the lowest level, then the ordinary default. |
| 1, 2, 7 | The ordinary default difficulty remains. Advancing once gives Pro and advancing again returns to the lowest level. |
| 7, 7 | The selector still reaches the reverse row. This control stopped at the second reverse choice. |
| 7, 2 | Six forward courses are available. The selector stops at the sixth. |
| 7, 7, 2, 2, 6, 6, 1, 1 | Six forward courses, thirteen cars and the extra difficulty remain. |
| 1, 2, 6, 7, 3, 5, 8, 9 | Twelve courses, thirteen cars and the extra difficulty persist. Normal boards, a moving timer and upright world are restored. |

The last of rows 2 and 7 controls the available set even when it reduces the visible count. In contrast, repeated entries for the extra car and difficulty still leave them available. These trials test the visible choices and do not establish how the original stores them internally.

An isolated row 6 activation followed by a normal exit and restart left the extra difficulty selected. Keep that setting and start the first circuit with the default automatic car. Compare against a control using the same car and Pro. At Pro the opponents had visibly different bodies and paint. At the extra setting the player's choice stayed the same and all distinguishable opponents had the blue body, central fin and single rear exhaust of the extra car. The distant grid positions overlap, so the picture alone cannot identify nine opponents independently.

## Implementation

Set `PostFx::flipHorizontal` and `PostFx::flipVertical` for the race session. Both default to false and are independent of optional lens effects. A colour frame with an active axis renders the scene, vehicle and sharp world effects into a display-sized RGBA8 target. Allocate it on first use and retire it with the other size-dependent targets. The ordinary path continues to write directly to the back buffer.

Before the first HUD or fade draw, a fullscreen post pass copies the completed scene to the back buffer. For each axis choose a first source pixel and step of +1 or -1. An integer texture load avoids filtering or another display transform. The same mapping applies to the ordinary blit, DLSS and the post composite. A frame without a HUD or fade still completes the pass before capture. The back buffer then holds the transformed world and upright screen overlays.

The original draws its dashboard separately from the world. The modern interior is three-dimensional and rendered with the scene, so a second projection preserves the orientation of the driver’s own cockpit when the outside world is horizontally reflected. See the [integration tests](20261217_144942_race_shortcuts.md). The camera policy for vertical mode and the physical steering input belong to the separate race integration.

## Focused checks

- The native CPU test passed all 32 cases across four synthetic dimensions, four axis combinations and the optional lens effects enabled or disabled. It checks bounds and pixel addresses, including odd display sizes and the single-pixel case.
- DXC compiled all 24 scene, blit, overlay and post-program entries used by the changed renderer. MSVC compiled PostFx.cpp and Renderer.cpp under C++17 with warning level four and strict conformance. The compiled pixel shader places the origin and step at byte offsets 112 and 120 in a 128-byte constant buffer, matching the native structure.
- These checks exercise shader compilation and the CPU mapping. Validation of the rendered frame with live race input, HUD and replay requires the separate integration build.
