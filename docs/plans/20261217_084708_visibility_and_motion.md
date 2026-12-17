# Track clearance, smooth scenery and cockpit sightlines

## Goal and evidence to gather

The owner reported lamps and trees projecting through walls on the third
course, visibly stepped environment animations and an interior mirror that
hides the apex on right turns. Measure placement against the local road and
walls, sample the existing animation clock and compare the driver's view
before and after. These are owner-requested visual refinements. Keep the
original animation period, driving rules and trace results.

## Design and verification

- Correct roadside placement from measured geometry. Use general rules,
  protect overhead and distant scenery and check both directions.
- Interpolate at render time for at least 30 distinct samples per second
  when the display rate permits. Preserve loop boundaries and static art.
- Improve the driver's forward sightline while retaining a functional
  rear-view mirror. Verify the result through right-hand bends.
- Keep evidence private. Use separate build and output directories. Run
  focused synthetic tests, validate real local data and share the full
  regression pass. Retain all historical recipe files.

## Progress

- Began from the tested All tracks build plus the tested local installer
  fix. The installed files, game archives and user profiles remain read-only.
- Owner addition during testing: remove distant object pop-in, especially
  the cable car on course two. The existing camera depth check separately
  hid whole moving models and pose blocks at the original 171.1 m HI depth.
  At HI use the renderer's full draw range, as for the static course. Keep
  LOW and MID available. Check both directions, camera changes and mirrors.
- The previous 24 Hz pose clock held a single key. The texture clock held
  a whole sequence frame, sometimes for more than a tenth of a second.
  Preserve each clock, interpolate transforms and coverage-aware texture
  samples at render time and keep stepped playback for reference.
- On the third course, the previous placement allowed five tree origins
  and ten lamp bases over the driving surface. Correct from the oriented
  walls, the measured trunk envelope and the ground level. The initial
  goal of preserving the lamp count changed after the first trial below.
  Preserve the footprint of the driving surface.
- At neutral eye height the cabin mirror intruded below the horizon. Raise
  the mount under the header and refit the glass to the rear aperture.
  The new lower edge is above the horizon at all 27 sampled head offsets.
- All twelve native test scripts passed. The pose and texture tests sample
  30, 60 and 144 frames per second. Across the twelve locally generated
  layouts all 23,816 source matrices survived at their keys and every
  changing interval had a distinct midpoint.
- The first HI check kept all 96,160 path and pose samples eligible for
  drawing across the twelve layouts. The second course's distant moving
  model went from zero to all 601 samples. Check actual rendered views as
  well, since terrain and fog can still obscure eligible objects.
- The first generation trial exposed additional trunk intrusions in groups
  and lamp spacing changes on other courses. Preserve safe placements and
  check both sets of vegetation before accepting the generator changes.
- Confirmed the cable car from the road at the same time and camera. The
  original project build showed the cable alone and the new HI view also
  showed the cabin. The mirror's lower edge rose by 103 pixels at 1080p
  at neutral eye height. All 27 sampled centre reflections still clear
  the rear aperture. The effective rear field remains partial.
- The production build and both CC0 sample packs passed. All 658 Python
  tests passed without skips. The 45 embedded generator files match the
  isolated workers. With identical content, all 21,600 command-line
  frames across twelve layouts matched byte for byte in the physics and
  cockpit traces. All twelve saved replays and six attract sequences
  passed. The source keys match at all 175,729 saved replay times and
  22,146 attract times.
- A separate ten-car classic race reproduced the body alignment failure
  on the previous and current engines at the same instant, with identical
  physics traces. Recorded the additional case on [#38](https://github.com/danmigdev/the-screamer-experience/issues/38#issuecomment-7800126403).
- The placement-only trial preserved the lamp count on all six original
  meshes. Regenerating the third circuit with the realigned tree groups
  opened a new site for one procedural lamp. The closest classic foliage
  moved from about half a metre to over four metres away. The additional
  lamp clears the wall and its nearest neighbour by more than the planner
  requires. Retain the safe site without imposing a per-track count.

## Updated lamp requirement

The owner clarified that a freestanding street lamp must stand just
outside the asphalt, on a shoulder reachable by cars. This supersedes
the first trial's practice of moving conflicting posts beyond the wall.
Keep tree clearance separate. Find the paved edge on each side, check
the base footprint, the nearest wall and the actual knock-over rule, and
try a nearby station when the shoulder is too narrow. Prefer the existing
facade lighting where a barrier meets the pavement. Keep the road and
wall definitions unchanged. Check every generated street post with the
engine, including both directions, and repeat the common regression on
the final generator. The earlier #182 frames document the first trial.

## Final roadside verification

- Locate the first grass or dirt beside the pavement in a transverse
  section. Set the centre one base radius plus 15 cm beyond the edge,
  checking the footprint against the visible ground. Require room for a
  passing car on the racing lines and a reachable base inside the barrier.
  If nearby sites fail, leave the lane clear and try a facade light in
  town. The resulting night lighting is sparser along walls.
- Checked the visible ground under the low vertices of every street post
  and sampled the base and the surrounding road edge. All 111 posts sat on
  grass or dirt. A separate native check found contact from the driving
  surface and triggered the falling state for each post in both directions.
  At corners, measure clearance to the finite wall segment. Extending a
  neighbouring wall past its endpoint gave a false alarm in the first
  diagnostic. The fifth course has no drivable verge and uses wall lights
  and floodlights. See the [matched day views and results for #182](https://github.com/danmigdev/the-screamer-experience/issues/182#issuecomment-7801336061).
- Repeated the release build, twelve native scripts, both sample packs
  and 659 Python tests. Both generation modes verified 333 files apiece,
  produced identical core track files and passed 486 menu checks each in
  fresh isolated installations. The CPU atlas comparison against the earlier
  recipe found a one-level change to the green channel of one pixel.
- Physics and cockpit traces matched between engines for all 21,600 frames
  on identical regenerated input. Comparing the previous scenery with the
  new scenery changed lateral avoidance on the reverse layouts of courses
  one, three and four. Progress, speed, wall penetration and contact counts
  matched. Racing lines, camera files and driving files remained identical.
  The separate ten-car body check still exceeded its tolerance on one of
  37,210 car frames. Its physics trace matched the previous build exactly.
- Review the combined work before recording the contributor's sign-off.
  Existing installations require local regeneration for new placements.
