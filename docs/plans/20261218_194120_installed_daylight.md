# Installed cabin and glass verification (#258, #24, #25)

## Goal and measurements

The near-side mirror image on two native cockpit frames was upside
down. The smooth paint normals interacted with the optical plane.
Measurements before the runtime correction found a vertical correlation
of about -0.96 and -0.98 for the two affected planes. Both planar
references were above +0.99. The remaining driver-side image also
showed a bent barrier. Body shape, detachments, hinges and pane
orientation do not need to change.

The other visual change is smoother window illumination on the cabin
materials including the driver's gloves. Keep the two changes separately
reviewable. Use the same private CPU generation, since neither the
normal pass nor the window illumination alters generated files.

## Verification

Run the native and Python suites on the selected source. Verify the
installer with the locally generated payload, both paints, instrument
states, both mirror panes and daylight, dusk, rain and night. Capture
paired native views of all seven cars and measure memory and frame times.
Record inherited contact failures independently, preserving the original
threshold checks. Keep the review and the installation local.

The private v83 installation validated all 357 files. Thirteen actual
selections passed 312 assertions. The installed menus passed another
603. Daytime frames on this installation confirm that both inverted
mirrors now show the road below the barrier. The bent lane marking on
the third car is straight again. The corrected engine passed twelve
native suites and the two trace controls.

On a separate 130-second grid with a model swap, an AI opponent rose
254.1 mm above its chassis at 70.23 seconds, exceeding the 250 mm
guard on two frames. The original v0.10.0 executable and its content
reproduced the exact same failure. Both traces have SHA-256
bd9a40ba23dd86b343e0352cae8b09040f30ebdb97da75fef0f2e94aedc2cd71.
Do not change the ride model or threshold as part of the cabin work.

The first package fixture could not find both required SDK notices
inside the isolated worktree. The local SDK matches all five runtime
inputs. Restoring its two original notices enabled the packaging
fixture. Run the entire suite on the combined cloud revision.

## Combined installed checks

The updated cloud-only build passed all 903 Python tests with no
skips. The later mountain build passed all twelve native suites and
installed the private v85 content with all 357 hashes intact. Its
thirteen selector launches passed 312 assertions. The installed
selectors, reverse and forward launches, gearbox and cockpit scripts
passed 603 checks. Each of the seven cars reproduced both reference
driving traces and all vehicle samples after the wall clock field.

All five Shadow contact runs matched the earlier tyre baseline byte
for byte. The full race and four collisions supplied 98,432 tyre poses.
The comparison repeated 103 distance queries on the actual installed
geometry. No contact or clearance violation was found for this model.
The twelve layouts retained the selected Tiger wheels and the verified
body and contact positions. In a separate five-scenario check of the
other grid containing the lifted AI car described above, all five
traces and contact metrics matched the control, including its failure.

The pause probe used the engine library and installed data in isolated
profiles. All seven drivers reached both endpoints on all available
axes with the lamps off and on. Across 410 paused updates all ten car
positions, the clock and the replay count stayed fixed. All fourteen
resulting replays were byte-identical to their uninterrupted controls.
A second series with the manual paints and the automatic prize car
added accelerator, steering, braking and shifting inputs. All fourteen
additional replay pairs matched. Across the two series the 820 paused
updates also preserved race state. An independent front-end check
covered all thirteen entries and partial mirror layouts in 3,631
assertions. Per-model settings survived reopening. Cancel and restore
returned the expected values. This exercise covers the race session, controls
and persistence. It does not measure rendered reflection quality.

At a neutral seat the left mirror apertures matched the earlier doors.
At the lowest rear seat one door hides 5.18% of the former glass area
along the lower edge. At four high forward positions an existing
pillar can cross a mirror centre in the driving view. All twenty
mirror centres stayed clear in their adjustment previews.

A separate boundary probe uncovered a pre-existing detail in the
command-line script reader. An upshift first due on a paused update
is consumed by the poll before the race accepts shifts. A bare pause,
an idle pause menu and seat adjustments all produced the same replay,
distinct from the uninterrupted run. Both polling and shift dispatch
match the base revision. This negative control is outside the 28
ordinary pairs. It does not show a dropped live gear change while
driving. Keep it separate from changes to the cockpit.

## Body coverage evidence

The installed engine captured 792 bare-body counts and 792 assembly
counts per model, for 11,088 angles and distances at 960 × 540.
Each bare-body command returned 1 and is recorded as a finding. The
sweeps reported 995,696 enclosed samples across 2,257 views. No
colour test threshold was relaxed. A CPU camera reconstruction matched
the enclosed count exactly on 11,005 views. The remaining 83 counts
differed by up to six samples. Native per-pixel maps were not kept,
so this comparison covers counts and matching camera poses only.

The largest enclosures opened when the individual wing, grille, mirror
mount, wiper or wheel was isolated. Nine single-pixel Shadow body
enclosures and a back-face sample did not persist at 32-fold local
resolution. This measures enclosed pixels. An opening that reaches
the silhouette escapes that test. The maintainer later identified
two such notches over the Shadow's front tyres. The separate front
wing plan records a projection check against the uncut body.
The selected stock Tiger wheels have 5,678 back-only samples in these
views. Eight overlapped the enclosed region and six persisted when
supersampled. The wipers had 37 back-only samples outside the enclosed
regions. Retain the requested original wheel geometry and disclose
these differences in the visual review.

## Full HD generation

The complete local Real-ESRGAN generation finished in 31 minutes
33 seconds. Verified all 357 files and 79 stage receipts independently
for each recipe. The HD run used 19 GPU stages and 31 batches. Across
the twelve layouts the scenes, cockpit payloads, driving tables,
ordered paints and prop geometry matched the CPU build. Differences
in 77 files were confined to textures and related metadata. Check
actual pixels separately in the isolated HD install.

The differences cover 45 PNGs, 20 metadata files and 12 prop
sidecars. Verified the HD result with the native installer in a
separate test profile. The installed files matched all 357 hashes.
Thirteen selections passed 312 expectations in addition to the 603
installed menu checks. All seven cars on both a forward and a reverse
course matched the previous release's physics traces and position
columns excluding wall-clock time. Body paint and the distinct lamp
layers differ for the paired entries. The alternate cockpit colours
affect the steering wheel, hands and sleeves and leave the geometry,
doors and instruments unchanged.

## Integrated generation and installation

Repeated the full generation for the revised arches, mirrors, tyre
shoulders and driver in v94 HD and v95 CPU. Both profiles verified
31 original inputs, 63 source hashes, 79 stages and 357 outputs.
Across twelve layouts the only 77 differences between profiles were
textures and associated metadata. The independent physical comparison
checked all 336 wheels, their hub faces, all 84 car contact records
and both paints. An early colour check compared all courses to the
first course. Repeating the original palette sampling separately for
each course accounted for the small colour difference.

Installed each profile with its own settings and data. In both cases
the runtime matched the build, all 357 files verified, 603 menu and
312 selection checks passed, and all thirteen entries launched.
All seven models on the forward and reverse controls matched the
v0.10.0 simulation records exactly. The 10,094 position rows per
profile matched after excluding only the host clock. All twelve
native test suites and 917 Python tests passed on the integrated
source. No generated game content or comparison images are included.

## Installed review and cost

The private v94 gallery includes the seven original dashboards,
fourteen matched day and night pairs and twenty-nine 1080p60
clips. The exterior camera moved behind a barrier in the first
night recordings. Repeated all seven night rotations with the
vehicles stationary and checked the three position columns. The
15-second daytime rotations and the daytime and night cockpit
drives retain their motion. The extra exterior drive follows the
Shadow.

Used the installed executable for three consecutive 1,500-frame
cockpit runs at 1920 × 1080 with five opponents on the grid, no
upscaling and no vertical sync. The first run used v0.10.0 content.
The last two used the new content, first with the default finish
and then with the finish disabled.

| Content and finish | Median ms | 99th percentile ms | Peak working set MiB |
| --- | ---: | ---: | ---: |
| Previous | 5.14 | 6.50 | 1413 |
| Fitted | 7.82 | 9.20 | 1574 |
| Fitted, finish disabled | 6.64 | 8.18 | 1323 |

These are single runs on one system with different complete car
payloads. The peak covers the whole process. Both full runs had
four intervals above 1.5 times their respective medians. These
figures describe the grid view only.
