# Shadow material prototype for #20

## Scope and measurement

The owner asked for a more realistic finish after selecting the C exterior mirrors and
correcting the bonnet alignment. The local GPU pack already uses 4x Real-ESRGAN.
Matched 1080p day views show sharper markings and vents and a broad, flat-looking
painted panel. The existing shader gives the car a shared reflection strength with
a fixed grazing response. The user's livery, original silhouette, moving parts, alignment,
physics, time of day and paint swaps must remain intact.

## Design

Build an isolated runtime material study, using the existing HD content and measuring
coverage from the car mesh, draw semantics and sampled artwork. Compare the same car
and camera against the unchanged renderer. Preserve the existing glass, mirrors, lighting
controls and damage. Separate lacquer reflections and surface texture from the dark,
matte and polished parts. Assess the cockpit as a distinct material pass. No imported
artwork, installer changes or edits to historical recipes. This study does not resume the
broader milestone or activate the staged car in the installed game.

## Verification

Record and recheck all input hashes. Use a separate release build. Compile all shader paths
and exercise the live D3D renderer, including a comparison with ray tracing off, night,
different paints where available, cockpit, exterior and movement. Check headless traces,
readability and temporal stability. Save comparisons and a 15-second orbit locally.
Document remaining limitations and request visual review before wider integration.

## Measurement and implementation

Recorded 732 input hashes and checked the pinned 47 source entries against the
previous generation worktree. The paired sample appends the chosen C mirrors after
HD generation. It uses the owner's Real-ESRGAN assets and the aligned bonnet from
the previous study. No edits to those inputs. The baseline uses the published engine
and a private profile. Camera poses are derived from a recorded start on this course.

- Added a developer preview switch, `--car-finish`. The loader tracks the repaired
  shell revisions and original model slot through grid reordering. The draw checks
  require glazing, two opposed lamps and four physical treads. Shared draw roles
  avoid changing the vertex or constant buffer layouts. Glass and mirrors retain
  their existing paths. The HD texture switch can bypass all three effects.
- A folded lens mask combines the measured positions, source brightness and orientation.
  The coating uses the existing reflection ray with a material-dependent spread. The
  remaining lighting follows the weather, sun, surface and lamp damage. Original decal
  colours are retained. The tyre gains circumferential channels on the tread. The disc
  follows its actual bevels. Cabin grain and thread follow the rest frame, protecting
  gauges, wheel grip sectors, glass, pointers and emissive parts.
- The first trial made the red paint look pink and showed streaks in the lower bumper.
  Version two uses symmetric differences within each HD rectangle for relief, a softer
  reflection blend, a shallow panel crown relative to the measured cabin and more visible
  grain inside. Both stages keep the geometry, driving and head positions untouched.
  No additional scenery rays or HD sidecars are required.
- The CPU guard tests passed in the full native engine unit suite. The first release
  configuration compiled both raster and ray-traced shaders. Tests and captures are
  private in `work/20_materials/20261218_123842/`.

## Final evidence

The second release build compiled the raster and ray-traced variants. Its executable
SHA-256 was `aada70c334d795da6dfe22f367d77331a36a64f4a02daf4e97fded3693635d57`.
The engine unit, tyre support and 520 classic driving checks passed, as did the
181 selected Python tests. Two 12-second headless runs matched the published
v0.10.0 traces byte for byte, including the position log from the simulation
clock onwards. The forward and reverse trace SHA-256 values were

- `26b7959ceb288eb4c7aea93f2672f001fd26a93930f1a547583edc8fc4797787`
- `7a74e142a224adf6fddc3b22467159692886cf1b74f3442467b576373f8b8871`

The private comparison page shows eleven 1920 × 1080 pairs with matched arguments
and an in-engine 15-second orbit at 60 fps (900 frames). Both the disabled build
and the HD bypass matched their respective v0.10.0 nose captures pixel for pixel.
The bonnet stem was half a pixel from centre in both versions. Mean absolute
second differences in the same bumper patch fell from 5.68 to 3.55 between the
first and second trials. Rechecked all 732 input hashes and 47 pinned sources.

The camera orbit shows the reflections moving over the paint. The original angular
profile is still apparent at the bumper and arches. The flutes, gaps, tread grooves
and trim grain are surface shading. Deeper recesses, interior fittings and rounded
panel edges would need mesh work. Keep the study opt-in pending evaluation.

### Cost in the fixed front view

Same executable, 1080p, no VSync, Streamline or recording. With 300 frames, off
then on, median frame times were 5.10 and 5.13 ms. The 99th percentile increased
from 9.34 to 43.88 ms, prompting a 1,500-frame repeat in reverse order. In that run
the median was 4.86 ms on and 4.63 ms off, the 99th percentile was 7.42 ms on
and 6.42 ms off. Spikes occurred in both modes. These timings describe one
stationary close-up on this machine. Full race performance remains unmeasured.

The local #255 wheel repair also supplies the Shadow's existing material roles. Preserve the opt-in finish for revisions 7 and 8 with and without exterior mirrors. Retain the model guard, the original revision 5 and 6 support, and refusal of unknown revisions.
