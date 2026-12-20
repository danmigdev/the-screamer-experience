# HD mountain coverage (#45)

## Observation

The locally generated panoramas include an alpine bank with bright snow
and dark faces, broad warm rock, low urban skylines, distant haze, water
and a painted night sky. Counting the first dark pixels below open sky
misses the blue mountain faces. A painted cliff may start well above the
horizon. Keep the existing skyline for the sun and atmosphere unchanged.

## Plan

At load time estimate a continuous textured ridge from the extended HD
image. Require daylight and a broad, coherent band with relief. Retain
snow only when supported by neighbouring rock. Suppress buildings,
greenery, flat water and clouds. Store coverage in the otherwise unused
alpha channel for the extended panorama. Preserve the supplied RGB,
legacy aspect ratio, original game files and generated files on disk.
No generator or recipe changes.

## Checks

Use invented daylight, night, mountain, snow, coastline and built
skyline cases. Test the horizontal wrap, non-mountain rejection,
unaltered RGB and the legacy fallback. Inspect coverage on all six
private local panoramas and supply private masks to the paired shader
checks. Finish with matched daytime, weather, low-detail and night
views in the separate renderer review.

## Design choices

The shape and colour thresholds are general image-processing choices.
No palette samples, per-track directions or measured ridge coordinates
are embedded. The search covers the lower third of the extended dome.
A daytime brightness check excludes painted night. Warm and cool faces
use opposite colour gradients. A small per-channel dead band rejects
neutral walls. The cool ramp tolerates ten percent curvature around
green. Bright snow can bridge a short gap surrounded by cooler stone.
A majority of columns must support deep faces. Slant and relief checks
exclude flat sea and stepped towers. Two circular passes in each
direction trim spikes inward. Coverage starts half a source texel inside
the silhouette. These are conservative tests for broad continuous
mountain banks. An isolated hill or a hazy distant range may be skipped.

## Private CPU results

The synthetic native regression passed for both types of relief, enclosed
snow, a spike across the seam, painted night, clouds, sea, towers, trees,
the small-image guard, truncated input and the legacy aspect ratio.
The two repeat passes over the six HD inputs agreed byte for byte.
RGB was unchanged. Coverage followed the width of both mountain banks
without holes. The other four masks were empty. The largest contour step
was two HD rows between adjacent columns. The wrap differed by at most
one row. Against a separate colour check at source pixel centres, no sky
or foliage samples received coverage. The conservative edge margin
leaves some snow at the silhouette unchanged. The mask is computed
once for the loaded RGBA image. The menu backdrop uses a separate upload
path. Existing legacy panoramas retain all four channels.
