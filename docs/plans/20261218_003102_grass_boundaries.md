# Grass colour and placement at walls (#48)

## Goal and observation

On the first installed circuit grass has been reported as grey and
visible through buildings or barriers. Keep the original course,
walls and handling. Locate the cause before choosing whether to
correct placement, lighting, texture sampling or occlusion.

## Measurements

Use the local installed generation. Compare grass on and off on the
same recorded approaches, including opaque surfaces at the verge.
Check how the exporter identifies grass and where it stores the
surface colour. Compare the sampled original ground, the installed
geometry, the material read by the shader and the final pixels. Check
whether any roots or tips cross a physical wall and whether the
depth test accepts an occluded sample. Distinguish a position error
from a material error and from temporal reconstruction.

## Design and verification

Choose a general geometric or material rule supported by observations.
Keep game data, temporary instruments and all recordings private.
Test invented edge cases, the first installed track by day and night,
other tracks as controls, weather and representative race, replay
and intro cameras. Save before and after frames and a 15 second
comparison. Check unchanged headless physics and include the shared
native, Python, sample pack and installed menu regressions.

## Reproduction and decision

Inspect the first forward track in the installed content with a
fixed eye on the road facing the inside wall near the first bend.
Compare a second eye low along the wall and a third on the grass
behind it. Use 640 by 400, noon, clear, no postprocessing, no ray
tracing, no upscaling. The wall is opaque. Grey and yellow blade tips
appear on its road face. The meadow behind the wall already looks
green. With grass disabled, those tips disappear.

The installed file identifies grass by material and upward-facing
triangles. Over 93% of samples on the dominant material meet the
exporter's green test, but columns at both ends have almost equal
red, green and blue values. The wall intersects the grass plane at
the end of its texture coordinates. Sampling this grey part makes
grey blades. Check saturation per texel before growing near blades
or distant cards. Leave the paving visible through the gaps and
keep the colour of the underlying texel for vegetation.

The clearance pass rejects steep triangles before checking whether
they cover a root. A vertical wall has no area in the horizontal
projection, so a height test alone cannot protect it. Index steep
faces too and check the distance to the finite projected triangle
within the vertical reach of the foliage. Cover blades leaning
towards the wall, wind, trampled blades and the rotating far cards.
Keep overhead bridges and other road layers separate. Neither the
export format nor the physical barriers need to change.

## Checks and results

The engine unit test covers vertical and cutout surfaces, endpoints,
opposite sides, upper and lower storeys, far cards and an open patch.
The release build and engine unit suite passed. Six interleaved field
builds per version on the first circuit took median 1.10 s before
and 1.16 s after on this machine. The extra work happens at loading
time. All four circuits with grass built successfully. No recipe or
installed asset changed.

Compare frame 7 with the same view with grass disabled, counting a
pixel if any colour channel differs by more than four levels. The
road-facing wall changed from 1,824 such pixels to zero. A low view
along the wall went from 681 to 10 across the whole frame, which
includes the verge. The open lawn remains green. A central 250 by
110 pixel patch retained the same mean RGB to two decimals across
seven weather presets at noon and 23:00, including fog and rain.

Private checks include seven fixed views, a 15 second comparison
moving past the wall and around the grass, and 340 samples at the
two times of day from chase, cockpit, saved replay and intro runs.
The before and after comparisons use unscaled raster output. These
are repeatable samples. Other viewpoints remain untested. The
local comparison also uses the original atlas at the same camera
with HD, blade and ground enhancements disabled.
