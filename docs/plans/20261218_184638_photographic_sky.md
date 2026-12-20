# Photographic daylight over the fitted cars

## Goal

The driver should see a natural atmosphere through the windscreen and
in polished surfaces. Keep each circuit's own silhouette, weather,
cloud arrangement and night identity. Preserve the original and legacy
paths, menu backgrounds, generation inputs and historical recipes.

## Prior evidence and approach

The day sky work in #45 measured the panorama wrap, the polar cap,
the skyline transition and the coverage in the shared SkyColor path.
The current extension already provides track-specific cloud structure.
The installed view has a saturated, painted gradient and flat highlights
at noon. Measure the six locally generated panoramas first. Apply the
new lighting only to their open upper sky through the existing mask,
using one world-space response for direct and reflected views.

Use a short optical path approximation for Rayleigh and aerosol
scattering, estimate cloud density from the local source and shade
its sunward shoulders and recesses. Fade the response with sunlight
and haze. Avoid new textures, temporal randomness, screen-space
dependencies and sampling across the painted horizon.

## Verification

Record the measurements and choice here. Check the original low
detail path and dusk and weather limits, the sky wrap and the cap,
and source identity in silhouettes. Exercise the existing synthetic
tests and compile all affected shader entry points with and without
ray tracing. Inspect private projections before handing the patch
to integration for matched engine views. No engine, external media,
network, generation pin changes or publication in this worktree.

## Candidate and evidence

The six local panoramas range from highly saturated blue to muted cloud
cover and a dark night. Some mountain faces are blue enough to pass
the broad CPU skyline classifier. The first projection washed those
faces out. The final shader keeps the skyline test and additionally
rejects low-blue and cyan-dominant areas near the horizon. Track
colours are sampled from the current panorama and supplied environment.
The attenuation, phase, cloud exposure and grain parameters are new
rendering choices, independent of any particular circuit.

The shared panorama path invokes DaylightSky only on extended HD skies.
The painted, legacy, missing-texture and menu paths retain their prior
sampling. The daytime path reuses the fitted cloud texture and takes
two additional samples towards the sun. The same direction and world
light drive on-screen sky and escaped reflection rays. The existing
environment still applies twilight, weather and night lighting.

* All nine Scene entry points in the build variants compiled with DXC
  at full optimisation and warnings as errors, including the two RT
  pixel shaders. All five synthetic sky generation tests passed.
* Private CPU projections used six existing generated panoramas and
  an invented constant sky. The numerical model sampled 88,450 directions
  per panorama. Every masked silhouette and below-horizon sample stayed
  unchanged. The painted-night panorama was identical throughout. A
  separate test kept 18,486 shaded blue terrain samples unchanged.
* The angular wrap and cap joins differed by less than 0.004 of one
  8-bit colour step in a limit probe with grain disabled. Grain itself
  is bounded to half a step. An elevation sweep, fully obscuring fog,
  the pole and repeated directions gave finite, repeatable values.
* These are CPU comparisons of the daylight term before the remaining
  environment and display processing. Check real cockpit, reflections,
  exposure, low detail and performance in the integrated engine before
  approval. No generated sky or measurement data belongs in the patch.

## Cloud detail follow-up

In the first native preview the bright clouds over the mountain circuit
looked overly smooth. A second version varies the existing cloud density
at three rotated scales. Its sampling coordinates come from the view
direction on the dome. A bounded slope near the horizon limits texture
frequency, and the density variation fades over thin haze and clear air.
No extra texture accesses were introduced in this pass.

All nine shader variants recompiled. The sky pixel entry point added
240 static DXIL expressions compared to the first daylight version.
The private CPU probes still preserved the masked skyline, shaded blue
terrain, below-horizon samples and night. In the mountain sky projection
the standard deviation of horizontal colour differences rose from
1.76 to 3.11 in 8-bit units. With a 0.005-degree yaw change the 99th
percentile absolute difference per channel was 1.03 in those units.
These numerical checks are separate from timing and motion assessment
in the actual engine.

A synthetic constant dome also exercised the production HLSL using
DXC constant folding. The probe passed and separately rejected the
deliberate removal of each of the silhouette, shaded ridge, full fog,
painted-night and sun-below-horizon guards.
