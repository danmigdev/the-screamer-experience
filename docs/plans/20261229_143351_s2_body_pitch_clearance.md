# #353 | Limit visual pitch when a sprung S2 shell crosses the road

## Observed behaviour

On repeated installed runs the visible shell intersects an opaque piece of road as the car pitches forward. Independent triangle tests and local texture checks found this on all three laps of each of four retained runs, in both light states and with two circuit layouts. The body contact box and all recorded player contacts remained clear. With the recorded spring pose and roll retained, removing the additional acceleration pitch alone eliminates the sampled intersections. There is no evidence for a change to the driving model or terrain.

## Proposed change

Test a draw-only limit on the extra pitch of a non-reconstructed S2 shell. Keep normal roll, springs, wheel poses and facing. Preserve the requested transformation if it clears the local chassis plane. Change only pitch that worsens an intersection. Do not query another road deck or alter the saved lean, spring state, car contacts or older titles. Compare the projected plane against actual local road height before choosing an implementation. The limit is a project rendering safeguard, with no new values attributed to the original.

## Tests

Use invented point clouds to verify rotation and pitch direction, already clear and already low shells, slopes, spring compression, facing, finite inputs and repeatability. Measure the baseline and limited poses against the same finite source triangles and verify actual draws. Check both lighting states, other circuits and input guards. Rebuild and compare the unmodified command-line trace. Keep private captures, geometry and measurements out of the patch.

## Plane control

The zero chassis plane alone misses most sampled road intersections. One shell is already above that plane but below the local road. Sample the floor nearest the tilted chassis at each low shell point instead. Exclude distant decks using the same body-clearance band as the contact box. Evaluate the requested pose first, then a smaller extra pitch only where it improves clearance. Keep the actual pose in the body inspection output. An S2 diagnostic recording of the rendered matrices must report a corrected draw faithfully. Verify the driving states and stored replay independently.

## Alternative control

The pitch-only adjustment with a small edge allowance clears the sampled player cases. On a second vehicle the spring and roll alone can still intersect the road. Compare a private arm that reduces the existing acceleration lean scale as a unit, preserving spring attitude and the ratio of longitudinal to lateral lean. Compare residual intersections, continuity, changes in otherwise clear samples and performance on the same recorded inputs before choosing either.

A shared adjustment increased the largest adjacent correction and affected clear lateral angles even where pitch alone was sufficient. Test a continuous two-stage reduction. Reduce pitch first, then roll only if pitch removal could not clear the floor. Apply the same interpolation controls to both arms. Check the known second-car residuals and the full recorded draw set for additional jumps.

## Selected implementation

Reduce roll and pitch together by limiting the same acceleration scale the regular draw uses. The spring transform, driver inputs and wheel transforms stay unchanged. A five millimetre margin protects short edges between sampled shell points. The one millimetre trial left four residual edge crossings in the target set. Try the requested pose first, then neutral lean. If both endpoints intersect, probe the interval for a better compromise. Otherwise bisect to retain as much lean as possible. Each evaluation is stateless, so revisiting a replay frame cannot inherit a different correction from earlier draws.

Use the same finite shell points as the collision bounds, ignoring decorative attachments. Apply the limit only to non-reconstructed models without a separate contact shell, with matched active S2 road tags and without the contributed pack material. Exclude legacy physics and contact queries. A replacement track can leave an earlier game tag intact. A replacement car can keep its pack material in an untextured scene. Neither should opt in.

## Evaluation and limits

Both shared and staged scale adjustments cleared all 545 targeted poses. Pitch alone with the same margin left four second-car overlaps. Across twelve four-car replays, changing both angles together reduced the largest step in the angular correction from about 0.060 to 0.041 radians compared with the staged adjustment. The number of steps over 0.020 radians was 39 versus 98. The final guarded code produced the same matrices as the shared trial for all 953,856 poses. The additional CPU cost in a separate headless sample including verification and matrix logging averaged about 0.019 ms per four-car update. This is not a GPU or live frame-time measurement.

The largest change spans a rapid rise of the road relative to the chassis on the same road face. It does not result from switching floors. This approach cannot guarantee continuous angular velocity, clearance above every point on a triangle, or full separation where the neutral pose is already low. The band omits some high surfaces. At one bridge a steep side panel gains one crossing while another clears. The new crossing is behind the default replay camera. Other viewpoints still need inspection. Keep the remaining intersections and independent landmark and timing checks open.

The physics trace reports the rendered body, so its body matrix columns intentionally reflect the correction. Driving values and contacts must remain identical. Check the command-line release trace, normal installed replays and separate wheel observations. Keep the private numerical records and game files outside the contribution.

## Guard checks

The synthetic terrain test covers opposite facing, simultaneous pitch and roll, a stacked road, neutral-pose intersections and an intermediate solution. It also checks the game's surface tag, replacement decks, contributed shells and invalid mesh references. A separate integrated matrix covered 21 cases in each of three builds. All 63 headless runs retained every non-body field exactly. Low invented shells forced the correction where untouched controls did not. The scope guard retained 1,770 intended samples and restored 2,519 unwanted ones, including untextured, textured and swapped models. On the combined build all four menu scripts passed in both configurations. Each build matched the released race trace twice.
