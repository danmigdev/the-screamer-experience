# Direction boards on both sides of a turn (#179)

## Goal and evidence

The [track audit](20261217_003709_track_audit.md) compared original
race footage on tracks 4 and 6 at 36.30 and 27.10 seconds with the
installed build at 26.40 and 20.60 seconds. The driver approaching a
right turn saw repeating arrows in the original. The corresponding
boards in the installation showed their blank backs with the posts in
front. Opposite boards on tracks 2 and 6 were readable.

Restore the markings facing the approach and keep the posts behind
the board. Check both racing directions, the working boards and
unrelated props. Keep driving and the original source assets intact.

## Investigation and implementation

1. Reproduce the two reported views on the merged baseline. Follow
   the source faces through the local sign builder, placement and
   reverse layout to identify where the visible side changes.
2. Derive a general rule from geometry and mapping. Avoid any asset
   names or per-track overrides. Exercise the failure and controls
   with invented geometry before changing generation.
3. If pinned tools change, create new recipe revisions for both
   generation profiles and preserve every historical recipe.
4. Compare freshly generated layouts, side views, road contacts and
   headless traces. Run the relevant suites and record the results.
   Keep all source data, generated files and captures local.

## Diagnosis

The CPU v99 race views reproduce the blank panels and exposed posts at
both reported frames. The source supplies opposite faces with the same
mapping at each point on the board. The sign builder keeps a readable
back but replaces a mirrored picture with a neutral cap. That protects
lettering. For a row of chevrons the reflection is intentional because
the other approach needs arrows pointing the other way.

Keep both supplied faces on supported boards with matching coverage and
mapping whose contrasting bands bend together at mid-height. Preserve
both sets of source UVs and end the posts under the panel. Check
mirrored lettering, straight and slanted stripes, absent backs,
dedicated plates and already readable faces separately. Reverse
layouts share the forward scene and have their own driving paths.

The original also has a counterintuitive case. In the private T7
recording from the [reverse wall checks](20261217_224722_reverse_wall_ends.md),
pause at 12.76 on the race clock, as the road bends left past the trees
on reverse track 6. The boards on the right point **right**. The picture
is fixed to the sign. Do not infer the arrow direction from road curvature
or flip the artwork when loading the reverse course.

## Implementation and checks

- On a wide board with supports and a shared picture, compare the
  coverage and UVs on both faces. Sample alternating light and dark
  bands at quarter, half and three-quarter height. Require repeated
  spacing and a common sideways displacement from both wings to the
  tips. The size, contrast and raster tolerances are design choices.
- The invented strip failed on the previous builder for each arrow
  direction. The tests now check the two halves of each face, texture
  coordinates, post footprint, post height and the single-sided and
  two-sided controls.
- Comparing the old and new builders on the six forward layouts found
  five changed sign meshes, all repeated chevrons, at 57 placements.
  The new recipes are Real-ESRGAN v100 and CPU v101. Only the sign
  builder and the recipe selector have new source hashes.
- The release build, two sample pack checks and all 13 native suites
  passed. The baseline race traces cover 40 seconds on each of the
  twelve layouts with the same ten-car grid used for the captures.
- The pinned Python run passed 886 tests and skipped 48 optional cases.
  All 48 passed separately with local inputs. Six body-repair tests
  require a fresh export before the body rebuild. They rejected the
  finished bodies as expected and passed on that earlier stage.
- The left-turn boards on track 2 are clear at frame 1645 in this run.
  The car is already past them at the earlier audit's timestamp.

## Clearance regression

The first attempt reused the ordinary two-sided sign construction.
It widened the panel and centred the supports. The classic runs matched,
but a 90-second run without driving data diverged on reverse track 4
at frame 1433. The first difference was a lateral steering adjustment
before the car reached the boards. The engine measures available room
along the racing lines against the scenery.

The revised version keeps the panel depth and the horizontal positions
of the posts. It stops them at the panel's lower edge. A focused repeat
on all ten affected layouts matched the old 90-second traces. The test
fixture also compares the footprint against a single-sided sign with
the same outline.

## Generation comparison

Generated both profiles from the same reference archives and checked
the two receipts and every recorded file by path, size and SHA-256.
Each comparison (v98 to v100 and v99 to v101) kept 321 of 356 payload
files identical, including every driving file, image and texture pack.
The first circuit was unchanged. For the other five circuits the 35
differences were all accounted for.

| Files | Count | Reason |
| --- | ---: | --- |
| Forward and reverse scenes | 10 | Replace the neutral caps with mapped faces and shorten the posts. |
| Pose tables | 10 | Adjust index counts and offsets for the shorter mesh. |
| Vegetation reports | 10 | Only the triangle count excluding plants changed. |
| HD material reports | 5 | The board material's usage measurements changed. |

Both profiles produced identical scene files. For each changed layout
the indexed triangles outside the chevrons, including car parts, matched
byte for byte. The racing lines, atlas, animated block transforms and
the geometry addressed by their updated ranges also matched. Checked
both mapped faces, panel depth, post height and the unchanged horizontal
post coordinates at every affected placement. Each
profile's content index passed with zero problems. All 16 menu scripts
passed 1,296 checks per profile, including the three installed scripts.

## Race checks

Use the [issue's race settings](https://github.com/danmigdev/the-screamer-experience/issues/179)
with the current build. Capture the last frame with `--screenshot` in
place of recording a movie. The right arrows are visible at frames
1584 and 1236 on tracks 4 and 6 with both profiles. The left arrows
remain readable on track 6 at frame 1746. Reverse track 6 at frame
1640 matches the original's right arrows on the left bend. Reverse track 4 at frame
1465 is nearly edge-on. Fixed cameras on the two sides of the reported
boards showed opposite arrows without posts across either face.

For classic driving use the matching layout's driving data and
`--sim-only 40 --physics-trace` with the same grid. All 12 traces
matched byte for byte. The SHA-256 of their digest list was
`38bf1faa39b76e624c798a16d424628461a69a6622b66bcc5e43e54bb5910a17`.
Each line contains the layout suffix (1, 1I through 6, 6I), a space,
the lowercase trace SHA-256 and a line feed.

For the second comparison run each layout with just the track,
`--sim-only 90 --music off --no-damage --physics-trace` and an output
path. All 12 traces matched byte for byte. The digest list gave
`7d5ebd93a8d94969dc57a63525aceb0c8c6165e1c165868ce13f2e7ad668cb4a`.
On reverse track 4 the baseline and the corrected export both
gave `5b99053dc9a147cf15c911ed89eb76e6bcdbf941628b7a5a8945a5a7edf2d693`.

The new back faces and shorter supports change the scenery used for
collision. The engine reported unchanged surface counts on every
layout. Wall counts rose by one face per board on four circuits and
stayed the same on the other two. The race comparisons exercise the
driving lines. They do not establish that deliberately driving into
a post off the road gives identical contact.
