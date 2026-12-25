# Streamline allocation across menu sessions

## Goal and observation

Keep the first DLSS preparation on a direct launch. Avoid invalid resource requests after a menu or an earlier race has already evaluated DLSS. The private 1280 by 720 DLAA menu run using engine 400ebca2 reached four sessions. In the two race preparations, allocation requested frame zero while the current token was later in the sequence. The runtime reported a missing scaling input and an invalid parameter on each attempt. First use still succeeded.

## Design

Keep the monotonic token sequence for visible frames. Skip the optional allocation when frame zero has passed. Let the usual evaluation create resources for a later session as it already does after an unsuccessful allocation. Preserve the offscreen graphics work, first-use fallback, simulation clock, history and camera resets.

## Tests

Repeat the menu, attract and race sequence on the same display profile with the local optional libraries. Check the log, window probes, paused clock and final upscaling mode. Repeat the direct Quality and Balanced cases with frame logs and physics traces. Preserve the preceding acceptance archive and review patch separately.

## Release check

Build a separate Windows release and place the optional runtime alongside the engine. With Streamline enabled, launch the menu at 1280 by 720 in DLAA with raster lighting. Go from the selector through the attract race to the main menu, then start a race, visit Settings and return. With frame logging and verbose output, check that the four session end lines retain DLAA. Both race views should be prepared without a missing tag or invalid allocation message. Compare the paused clock before and after the Settings visit. Launch direct 4K races in Balanced and Quality separately to exercise allocation on frame zero.

The new engine SHA-256 is `aae3741035ee08ef02e94baa165fe16a3a3d3e0740d9d05f1bec9be11687794f`. The private ZIP SHA-256 is `1717b63369ac4464de210992b8775117d22358e339a9d0f78485cc4f520b8a11`. Eleven allowed members and four pinned notices verified. Only the Streamline source changed among the packaged build inputs.

Both missing tag errors disappeared. All four sessions kept DLAA, and the pause held for 120 checked intervals. The driving peak was 51.861 ms. The menu still waited for car loading and one shutdown probe took 128.395 ms. The direct 240-frame Balanced and Quality runs peaked at 14.375 and 19.329 ms. Both driving traces matched the preceding candidate. The upscaled images differed by a mean absolute 0.0084 and 0.0044 per RGB channel on a 255 scale. All 1,572 menu assertions passed. The full twenty-session comparison and 978-test suite in the preceding report belong to engine 400ebca2.
